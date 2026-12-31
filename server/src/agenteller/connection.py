"""One device's connection, from the login until it closes."""

import asyncio
import json
import secrets
import time
from typing import TYPE_CHECKING

from starlette.websockets import WebSocket, WebSocketDisconnect

from agenteller.access import devices, login, password
from agenteller.access.gate import LOGIN_TIME
from agenteller.access.login import NotLetIn
from agenteller.access.password import Context
from agenteller.encoding import base64url
from agenteller.messages import (
    Cancel, Delete, Hello, HistoryRequest, Login, PhotoRequest, Pin, Preview, Refused, Rename, Retry, UserMessage, parse,
)  # fmt: skip

if TYPE_CHECKING:
    from agenteller.server import Host

VERSION = 1
MOST_WAITING = 2000  # messages a slow device can fall behind before it's disconnected


class Connection:
    def __init__(self, socket: WebSocket, host: "Host") -> None:
        self.id = ""
        self.name = "Device"
        self._agent_id = ""
        self._added_with = ""
        self._address = socket.client.host if socket.client else "an unknown address"
        self._socket = socket
        self._host = host
        self._waiting: asyncio.Queue[dict | None] = asyncio.Queue()

    async def run(self) -> None:
        await self._socket.accept()
        sender = asyncio.create_task(self._send_waiting())
        try:
            async with asyncio.timeout(LOGIN_TIME):
                if not await self._log_in():
                    raise Refused("login_failed", "This device isn't known, or the code or password is wrong.")
                if not self.id:
                    return  # it only wanted a preview
                self._host.gate.logged_in(self._socket.client)
                hello = await self._receive_only(Hello)
            if hello.version != VERSION:
                raise Refused("unsupported_version", "The app and the server have different versions.")
            await self._stay(hello)
        except Refused as refused:
            self.send(refused.message)
        except (WebSocketDisconnect, TimeoutError):
            pass
        finally:
            self.close()
            await asyncio.gather(sender, return_exceptions=True)

    def send(self, message: dict) -> None:
        if self._waiting.qsize() > MOST_WAITING:
            self.close()
        else:
            self._waiting.put_nowait(message)

    def close(self) -> None:
        """Closes after sending what's already waiting."""
        self._waiting.put_nowait(None)

    async def _send_waiting(self) -> None:
        try:
            while (message := await self._waiting.get()) is not None:
                await self._socket.send_text(json.dumps(message, ensure_ascii=False))
            await self._socket.close()
        except (WebSocketDisconnect, RuntimeError):
            pass  # the device is already gone

    async def _receive(self):
        event = await self._socket.receive()
        if event["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(event.get("code", 1005))
        return parse(event.get("text") or "")

    async def _receive_only(self, *kinds: type):
        message = await self._receive()
        if not isinstance(message, kinds):
            raise Refused("bad_request", "The app sent something else than expected.")
        return message

    # Login

    async def _log_in(self) -> bool:
        """Whether the device was let in, or got the preview it asked for."""
        database, path = self._host.database, self._socket.path_params["path"].strip("/")
        context = Context(secrets.token_bytes(32), self._host.certificate.fingerprint)
        salt = password.salt(database, path)
        self.send({"type": "challenge", "nonce": base64url(context.nonce), "salt": base64url(salt)})
        try:
            request = await self._receive_only(Login, Preview)
        except Refused:
            request = None
        agent = self._host.agents.find_by_path(path)
        # Checked only now, because many connections can be open already when the limit is reached.
        is_refused = self._host.failed_logins.is_refused(self._address)
        if is_refused and isinstance(request, Login):
            # A stranger can have the same address as a known device, which still gets in with its key.
            request = request.model_copy(update={"invite": None, "password": None})
        try:
            if is_refused and not isinstance(request, Login):
                raise NotLetIn("Its address is refused for now.")
            if not agent:
                raise NotLetIn(f"It asked for “{path[:60]}”, but no agent has that address." if path else "It didn't ask for an agent.")
            if isinstance(request, Preview):
                self._send_preview(agent, login.preview(database, agent["id"], request, context))
                proof = "invite" if request.invite is not None else "password"
                detail = f"From {self._address}, with a good {proof}. This doesn't add it yet."
                database.log("A device looked at this agent", agent["id"], "device", detail)
            elif request:
                self.id, self._added_with = login.log_in(database, agent["id"], request, context)
                self._agent_id = agent["id"]
            else:
                raise NotLetIn("It sent something this server doesn't understand.")
        except NotLetIn as reason:  # nothing but login_failed is said before the login
            if not is_refused:
                self._log_failure("A device wasn't let in", agent and agent["id"], f"From {self._address}. {reason}")
                if self._host.failed_logins.add(self._address):
                    detail = "It failed to sign in too often. It can try again in 10 minutes. Devices already added still connect."
                    self._log_failure(f"{self._address} is refused for now", None, detail)
            return False
        return True

    def _log_failure(self, text: str, agent_id: str | None, detail: str) -> None:
        failures = self._host.failed_logins
        if failures.may_log():
            if failures.is_last_logged:
                detail += " There were many of these. More aren't listed for up to an hour."
            self._host.database.log(text, agent_id, "security", detail)

    def _send_preview(self, agent, extra: dict[str, str]) -> None:
        photo = {"photo": base64url(agent["photo"])} if agent["photo"] else {}
        self.send({"type": "preview", "agent": self._host.profile(agent), **photo, **extra})

    # After the login

    async def _stay(self, hello: Hello) -> None:
        host, self.name = self._host, hello.device
        agent = host.agents.find(self._agent_id)
        if not agent or not host.database.one("SELECT 1 FROM devices WHERE id = ?", self.id):
            return  # removed while it was logging in
        devices.connected(host.database, self.id, self.name, self._address)
        if self._added_with:
            detail = f"From {self._address}, with {'an invite' if self._added_with == 'invite' else 'the password'}."
            host.database.log(f"{self.name} was added", self._agent_id, "device", detail)
        host.database.log(f"{self.name} connected", self._agent_id, "device", f"From {self._address}.")
        connected = time.monotonic()
        store_id = host.database.meta("store_id")
        knows_this_store = hello.store_id == store_id and hello.last_change is not None
        self.send(
            {
                "type": "hello",
                "version": VERSION,
                "agent": host.profile(agent),
                "store_id": store_id,
                "features": {"cancel": True, "retry": True, "pin": True},
            }
        )
        self.send(host.chats.changes(self._agent_id, hello.last_change if knows_this_store else None))
        self.send({"type": "status", "agent_state": host.agents.state(self._agent_id)})
        host.devices.add(self._agent_id, self)
        try:
            while True:
                try:
                    self._handle(await self._receive())
                except Refused as refused:
                    self.send(refused.message)
        finally:
            host.devices.discard(self._agent_id, self)
            devices.disconnected(host.database, self.id)
            if host.agents.find(self._agent_id):
                detail = f"It was connected for {_length(time.monotonic() - connected)}."
                host.database.log(f"{self.name} disconnected", self._agent_id, "device", detail)

    def _handle(self, message) -> None:
        chats, agent_id = self._host.chats, self._agent_id
        match message:
            case UserMessage():
                chats.receive(agent_id, self, message)
            case HistoryRequest():
                self.send(chats.history(agent_id, message))
            case Rename():
                chats.rename(agent_id, message)
            case Pin():
                chats.pin(agent_id, message)
            case Delete():
                chats.delete(agent_id, message)
            case Cancel():
                chats.cancel(agent_id, message)
            case Retry():
                chats.retry(agent_id, self, message)
            case PhotoRequest():
                self._send_photo(message.photo_id)
            case _:
                raise Refused("bad_request", "The app is already connected.")

    def _send_photo(self, photo_id: str) -> None:
        agent = self._host.agents.find(self._agent_id)
        if not agent or not agent["photo"] or agent["photo_id"] != photo_id:
            raise Refused("not_found", "That photo has been replaced.")
        self.send({"type": "photo", "photo_id": photo_id, "data": base64url(agent["photo"])})


def _length(seconds: float) -> str:
    """Such as "1 hour" or "5 minutes"."""
    for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
        if seconds >= size:
            count = int(seconds // size)
            return f"{count} {unit}{'' if count == 1 else 's'}"
    return "less than a minute"
