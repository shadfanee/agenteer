"""The computers that are connected, and the agents on them. Each has a connector, which opens agents there.

The messages are described in docs/connector.md.
"""

import asyncio
import contextlib
import json
import secrets
from collections.abc import Callable
from typing import TYPE_CHECKING, Annotated

from pydantic import BaseModel, Field, ValidationError
from starlette.websockets import WebSocket, WebSocketDisconnect

from agenteller.access import computers as known
from agenteller.access.gate import LOGIN_TIME
from agenteller.access.login import NotLetIn
from agenteller.agents.agent import AgentProblem
from agenteller.agents.rpc import Pipe, PipeClosed
from agenteller.database import Database
from agenteller.encoding import base64url
from agenteller.messages import Login

if TYPE_CHECKING:
    from agenteller.server import Host

PATH = "_connector"
"""Where connectors connect. No agent can have this path, because theirs have no underscores."""
VERSION = 1
OPEN_TIME = 30  # seconds a connector has to open an agent
LARGEST_PART = 200_000  # characters, so that a part always fits in one WebSocket message
LARGEST_MESSAGE = 16_000_000  # characters an agent can say at once


class Program(BaseModel):
    """An agent that the computer offers."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    name: str = Field(min_length=1, max_length=60)
    problem: str = Field(default="", max_length=300)
    """Why it can't be opened yet. Empty if it can."""
    command: str = Field(default="", max_length=300)
    """What to type on that computer to solve the problem."""
    can_set_up: bool = False
    """Whether the connector can solve it by itself."""
    is_setting_up: bool = False


class Programs(BaseModel):
    agents: Annotated[list[Program], Field(max_length=100)]


class ConnectorHello(Programs):
    version: int
    name: str = Field(min_length=1, max_length=100)


class Channel(Pipe):
    """One open agent on a computer."""

    def __init__(self, link: "Link", number: int) -> None:
        self._link, self.number = link, number
        self.opened: asyncio.Future[str] = asyncio.get_running_loop().create_future()
        self._waiting: asyncio.Queue[dict | None] = asyncio.Queue()
        self._parts: list[str] = []
        self._size = 0
        self._ending = ""
        self._one_at_a_time = asyncio.Lock()

    async def send(self, message: dict) -> None:
        text = json.dumps(message, ensure_ascii=False)
        async with self._one_at_a_time:  # or the parts of two messages would mix
            if self._ending:
                raise PipeClosed(self._ending)
            for start in range(0, len(text), LARGEST_PART):
                part = {"type": "message", "channel": self.number, "text": text[start : start + LARGEST_PART]}
                await self._link.send(part | ({"more": True} if start + LARGEST_PART < len(text) else {}))

    async def receive(self) -> dict:
        message = await self._waiting.get()
        if message is None:
            self._waiting.put_nowait(None)
            raise PipeClosed(self._ending)
        return message

    async def close(self) -> None:
        if not self._ending:
            self.end("It was closed.")
            with contextlib.suppress(PipeClosed):
                await self._link.send({"type": "close", "channel": self.number})

    def arrived(self, text: str, has_more: bool) -> bool:
        """Takes the next part of a message. Returns whether it isn't too large."""
        self._size += len(text)
        if self._size > LARGEST_MESSAGE:
            return False
        self._parts.append(text)
        if not has_more:
            whole, self._parts, self._size = "".join(self._parts), [], 0
            with contextlib.suppress(ValueError, RecursionError):
                message = json.loads(whole)
                if isinstance(message, dict):
                    self._waiting.put_nowait(message)
        return True

    def end(self, reason: str) -> None:
        """Nothing more comes after what has already arrived."""
        if self._ending:
            return
        self._ending = reason
        self._link.forget(self)
        self._waiting.put_nowait(None)
        if not self.opened.done():
            self.opened.set_exception(PipeClosed(reason))
            self.opened.exception()  # nobody may be waiting for it anymore, which is fine


class Link:
    """One computer's connection, from the login until it closes."""

    def __init__(self, socket: WebSocket, host: "Host") -> None:
        self.id, self.name = "", "Computer"
        self.programs: list[Program] = []
        self._address = socket.client.host if socket.client else "an unknown address"
        self._socket, self._host = socket, host
        self._channels: dict[int, Channel] = {}
        self._last_channel = 0
        self._one_at_a_time = asyncio.Lock()

    async def run(self) -> None:
        await self._socket.accept()
        with contextlib.suppress(WebSocketDisconnect, TimeoutError, PipeClosed, ValidationError):
            async with asyncio.timeout(LOGIN_TIME):
                is_new = await self._log_in()
                if is_new is None:
                    return await self._refuse("login_failed")
                self._host.gate.logged_in(self._socket.client)
                hello = ConnectorHello.model_validate(await self._receive())
            if hello.version != VERSION:
                return await self._refuse("unsupported_version")
            await self._stay(hello, is_new)
        await self.close()

    async def _refuse(self, code: str) -> None:
        await self.send({"type": "error", "code": code})
        await self.close()

    async def close(self) -> None:
        with contextlib.suppress(WebSocketDisconnect, RuntimeError):
            await self._socket.close()

    async def send(self, message: dict) -> None:
        """Waits while the connection is slow. Raises `PipeClosed` if it's gone."""
        try:
            async with self._one_at_a_time:
                await self._socket.send_text(json.dumps(message, ensure_ascii=False))
        except (WebSocketDisconnect, RuntimeError) as error:
            raise PipeClosed(f"The connection to {self.name} broke.") from error

    async def _receive(self) -> dict:
        """Anything that isn't a message ends the connection, because only a broken connector sends it."""
        event = await self._socket.receive()
        if event["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(event.get("code", 1005))
        try:
            message = json.loads(event.get("text") or "")
        except (ValueError, RecursionError):
            message = None
        if not isinstance(message, dict):
            raise WebSocketDisconnect(1003)
        return message

    async def _log_in(self) -> bool | None:
        """Whether it was linked just now, or None if it isn't let in."""
        host, nonce = self._host, secrets.token_bytes(32)
        await self.send({"type": "challenge", "nonce": base64url(nonce)})
        try:
            login = Login.model_validate(await self._receive())
        except ValidationError:
            login = None
        is_refused = host.failed_logins.is_refused(self._address)
        if is_refused and login:  # a computer that's already linked still gets in with its key
            login = login.model_copy(update={"invite": None})
        try:
            if not login:
                raise NotLetIn("It sent something this server doesn't understand.")
            self.id, is_new = known.log_in(host.database, login, nonce, host.certificate.fingerprint)
        except NotLetIn as reason:
            if not is_refused:
                host.login_failed("A computer wasn't let in", None, self._address, str(reason))
            return None
        return is_new

    async def _stay(self, hello: ConnectorHello, is_new: bool) -> None:
        database, self.name, self.programs = self._host.database, hello.name, hello.agents
        if not database.one("SELECT 1 FROM computers WHERE id = ?", self.id):
            return  # removed while it was logging in
        known.connected(database, self.id, self.name, self._address)
        if is_new:
            detail = f"From {self._address}. Agents on it can be added now."
            database.log(f"The computer {self.name} was linked", None, "security", detail)
        database.log(f"{self.name} connected", None, "device", f"From {self._address}.")
        await self.send({"type": "hello", "version": VERSION, "addresses": self._host.connector_addresses})
        computers = self._host.computers
        computers.add(self)
        try:
            while True:
                await self._handle(await self._receive())
        finally:
            computers.discard(self)
            for channel in list(self._channels.values()):
                channel.end(f"The connection to {self.name} broke.")
            known.disconnected(database, self.id)
            database.log(f"{self.name} disconnected", None, "device", "Agents on it can't be reached until it's back.")

    async def _handle(self, message: dict) -> None:
        number = message.get("channel")
        channel = self._channels.get(number) if isinstance(number, int) else None
        text = message.get("text")
        match message.get("type"):
            case "agents":
                self.programs = Programs.model_validate(message).agents
            case "opened" if channel and isinstance(folder := message.get("folder"), str) and not channel.opened.done():
                channel.folder = folder
                channel.asking_mode = mode if isinstance(mode := message.get("asking_mode"), str) else ""
                channel.opened.set_result(folder)
            case "message" if channel and isinstance(text, str):
                if not channel.arrived(text, message.get("more") is True):
                    channel.end("It sent a message that's too large.")
                    await self.send({"type": "close", "channel": number})
            case "closed" if channel:
                reason = message.get("reason")
                channel.end(reason[:300] if isinstance(reason, str) and reason else "It stopped by itself.")

    async def set_up(self, program: str) -> None:
        """Has the connector download what the agent needs. It says so once that's done."""
        await self.send({"type": "set_up", "agent": program})

    async def open(self, program: str, folder: str) -> Channel:
        self._last_channel += 1
        channel = self._channels[self._last_channel] = Channel(self, self._last_channel)
        try:
            await self.send({"type": "open", "channel": channel.number, "agent": program, "folder": folder})
            async with asyncio.timeout(OPEN_TIME):
                await channel.opened
        except PipeClosed as closed:
            channel.end(str(closed))
            raise AgentProblem(str(closed)) from closed
        except TimeoutError as error:
            await channel.close()
            raise AgentProblem(f"{self.name} didn't open it in time.") from error
        except asyncio.CancelledError:
            await channel.close()
            raise
        return channel

    def forget(self, channel: Channel) -> None:
        self._channels.pop(channel.number, None)


class Computers:
    def __init__(self, database: Database, on_connected: Callable[[str], None], on_lost: Callable[[str, str], None]) -> None:
        """Both are called with a computer's ID, and `on_lost` also with a text for the user."""
        self._database = database
        self._on_connected, self._on_lost = on_connected, on_lost
        self._links: dict[str, Link] = {}
        self._closing: set[asyncio.Task] = set()

    def link(self, computer_id: str) -> Link | None:
        """Only if it's connected."""
        return self._links.get(computer_id)

    def add(self, link: Link) -> None:
        old = self._links.get(link.id)
        self._links[link.id] = link
        if old:  # from before its connection broke, which this side hasn't noticed yet, so closing it can take a while
            closing = asyncio.create_task(old.close())
            self._closing.add(closing)
            closing.add_done_callback(self._closing.discard)
        self._on_connected(link.id)

    def discard(self, link: Link) -> None:
        if self._links.get(link.id) is link:
            del self._links[link.id]
            self._on_lost(link.id, f"The connection to {link.name} broke.")

    async def remove(self, computer_id: str) -> None:
        known.remove(self._database, computer_id)
        if link := self._links.get(computer_id):
            await link.close()

    async def tell(self, message: dict) -> None:
        for link in list(self._links.values()):
            with contextlib.suppress(PipeClosed):
                await link.send(message)

    async def open(self, computer_id: str, program: str, folder: str) -> Pipe:
        """Opens an agent there. Raises `AgentProblem`."""
        if link := self._links.get(computer_id):
            return await link.open(program, folder)
        row = self._database.one("SELECT name FROM computers WHERE id = ?", computer_id)
        if not row:
            raise AgentProblem("Its computer was removed from Agenteller.")
        raise AgentProblem(f"{row['name']} isn't connected. Make sure it's on and its connector is running.")
