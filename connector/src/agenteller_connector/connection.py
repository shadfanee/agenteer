"""The connection to the server, as described in docs/connector.md."""

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import platform
import ssl
from collections.abc import Callable

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

from agenteller_connector import adapters, known, storage
from agenteller_connector.program import CantOpen, Program, choose_folder

VERSION = 1
PURPOSE = b"connector-login-v1"
LARGEST_PART = 200_000  # characters, so that a part always fits in one WebSocket message
CONNECT_TIME = 10  # seconds
LOOK_AGAIN = 10  # seconds between looking for agents that were installed or removed
PAUSES = (1, 2, 4, 8, 16, 30)  # seconds before each new try. The last one repeats.
log = logging.getLogger(__name__)


class NotLinked(Exception):
    """The server doesn't know this computer. Trying again wouldn't help."""


class WrongServer(Exception):
    pass


def base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def from_base64url(text: str) -> bytes:
    return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)


def new_key() -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    return key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    ).decode()


async def open_socket(address: str, fingerprint: bytes) -> ClientConnection:
    """Raises `WrongServer` before sending anything if the certificate isn't the right one."""

    class Checked(ClientConnection):
        async def handshake(self, *args, **options) -> None:
            certificate = self.transport.get_extra_info("ssl_object").getpeercert(binary_form=True)
            if hashlib.sha256(certificate).digest() != fingerprint:
                self.transport.abort()
                raise WrongServer
            await super().handshake(*args, **options)

    # The fingerprint is checked instead of a name, because the server makes its own certificate.
    encryption = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    encryption.check_hostname = False
    encryption.verify_mode = ssl.CERT_NONE
    encryption.minimum_version = ssl.TLSVersion.TLSv1_3
    return await connect(
        f"wss://{address}/_connector", ssl=encryption, create_connection=Checked, open_timeout=CONNECT_TIME,
        compression=None, max_size=2_000_000, proxy=None,
    )  # fmt: skip


async def stay_connected(link: storage.Link, on_connected: Callable[[str], None]) -> None:
    """Connects again whenever the connection breaks. Raises `NotLinked`. `on_connected` gets the address."""
    failures = 0

    def connected(address: str) -> None:
        nonlocal failures
        failures = 0
        on_connected(address)

    while True:
        problems = []
        for address in list(link.addresses):
            try:
                await Session(link).run(address, None, connected)
                problems = [f"The connection to {address} broke."]
                break
            except WrongServer:
                problems.append(f"{address} is another server.")
            except (OSError, TimeoutError, WebSocketException) as error:
                problems.append(f"{address} can't be reached ({type(error).__name__}).")
        pause = PAUSES[min(failures, len(PAUSES) - 1)]
        if failures < len(PAUSES):  # it can be away for days
            log.warning("%s Trying again in %s s.", " ".join(problems), pause)
        failures += 1
        await asyncio.sleep(pause)


class Session:
    """One connection, and the agents that are open over it. They're closed when it ends."""

    def __init__(self, link: storage.Link) -> None:
        self._link = link
        self._socket: ClientConnection
        self._channels: dict[int, asyncio.Queue[str]] = {}
        self._parts: dict[int, list[str]] = {}
        self._open: dict[int, asyncio.Task] = {}
        self._offered: list[dict] = []
        self._setting_up: dict[str, asyncio.Task] = {}
        self._failed: dict[str, str] = {}
        """Why agents couldn't be set up, by their ID."""

    async def run(self, address: str, secret: str | None, on_connected: Callable[[str], None], stays: bool = True) -> None:
        """Returns when the connection ends, or after the login if it doesn't stay."""
        fingerprint = from_base64url(self._link.fingerprint)
        async with await open_socket(address, fingerprint) as self._socket:
            async with asyncio.timeout(CONNECT_TIME):
                await self._log_in(fingerprint, secret)
            on_connected(address)
            if not stays:
                return
            looking = asyncio.create_task(self._look_again())
            try:
                async for text in self._socket:
                    await self._handle(json.loads(text))
            finally:
                tasks = [looking, *self._open.values(), *self._setting_up.values()]
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    async def _send(self, **message) -> None:
        await self._socket.send(json.dumps(message, ensure_ascii=False))

    async def _log_in(self, fingerprint: bytes, secret: str | None) -> None:
        challenge = json.loads(await self._socket.recv())
        key = serialization.load_pem_private_key(self._link.key.encode(), None)
        public = key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        signed = key.sign(PURPOSE + from_base64url(challenge["nonce"]) + fingerprint, ec.ECDSA(hashes.SHA256()))
        extra = {"invite": secret} if secret else {}
        await self._send(type="login", public_key=base64url(public), signature=base64url(signed), **extra)
        self._offered = self._offer()
        # Sent at once, and ignored by the server if it doesn't let this computer in.
        name = platform.node().split(".")[0][:100] or "Computer"
        with contextlib.suppress(WebSocketException):  # what it answered can still be read
            await self._send(type="hello", version=VERSION, name=name, agents=self._offered)
        answer = json.loads(await self._socket.recv())
        if answer["type"] == "error":
            if answer.get("code") == "unsupported_version":
                raise NotLinked("The connector and the server have different versions. Update both.")
            raise NotLinked("The server doesn't know this computer, or the code is no longer good. Make a new code and link it again.")
        self._keep(answer["addresses"])

    def _keep(self, addresses: list[str]) -> None:
        """The newest addresses, so that the server can still be found after one changed."""
        if addresses != self._link.addresses:
            self._link.addresses = addresses
            if storage.file().exists():
                storage.save(self._link)

    async def _look_again(self) -> None:
        while True:
            await asyncio.sleep(LOOK_AGAIN)
            await self._tell_changes()

    async def _tell_changes(self) -> None:
        try:
            offered = self._offer()
        except storage.Unusable as problem:
            log.warning("%s", problem)
            return
        if offered != self._offered:
            self._offered = offered
            await self._send(type="agents", agents=offered)

    def _offer(self) -> list[dict]:
        return [
            {
                "id": agent.id,
                "name": agent.name,
                "problem": agent.problem and self._failed.get(agent.id, agent.problem),
                "command": agent.install if agent.problem else "",
                "can_set_up": agent.can_set_up,
                "is_setting_up": agent.id in self._setting_up,
            }
            for agent in known.find_all()
        ]

    async def _set_up(self, agent_id: str) -> None:
        try:
            await self._tell_changes()
            log.info("Downloading what %s needs", agent_id)
            await asyncio.to_thread(adapters.download, agent_id)
        except adapters.CantSetUp as problem:
            self._failed[agent_id] = str(problem)
        finally:
            self._setting_up.pop(agent_id, None)
        with contextlib.suppress(WebSocketException):
            await self._tell_changes()

    async def _handle(self, message: dict) -> None:
        channel = message.get("channel")
        match message["type"]:
            case "open":
                self._channels[channel] = asyncio.Queue()
                self._open[channel] = asyncio.create_task(self._run_agent(channel, message["agent"], message["folder"]))
            case "message" if channel in self._channels:
                parts = self._parts.setdefault(channel, [])
                parts.append(message["text"])
                if not message.get("more"):
                    self._channels[channel].put_nowait("".join(self._parts.pop(channel)))
            case "close" if channel in self._open:
                self._open[channel].cancel()
            case "set_up":
                agent_id = message["agent"]
                can = any(agent.id == agent_id and agent.can_set_up for agent in known.find_all())
                if can and agent_id not in self._setting_up:
                    self._failed.pop(agent_id, None)
                    self._setting_up[agent_id] = asyncio.create_task(self._set_up(agent_id))
            case "addresses":
                self._keep(message["addresses"])

    async def _run_agent(self, channel: int, agent_id: str, folder: str) -> None:
        program = writing = None
        try:
            agent = next((agent for agent in known.find_all() if agent.id == agent_id), None)
            if not agent:
                raise CantOpen("This computer doesn't have that agent anymore.")
            if agent.problem:
                raise CantOpen(agent.problem)
            place = choose_folder(agent, folder)
            program = await Program.open(agent, place)
            log.info("Opened %s in %s", agent.name, place)
            await self._send(type="opened", channel=channel, folder=str(place), asking_mode=agent.asking_mode)
            writing = asyncio.create_task(self._write_all(program, self._channels[channel]))
            reason = await program.read_all(lambda line: self._pass_on(channel, line))
            await self._send(type="closed", channel=channel, reason=reason)
        except (CantOpen, storage.Unusable) as problem:
            log.warning("%s", problem)
            await self._send(type="closed", channel=channel, reason=str(problem))
        except WebSocketException:
            pass  # the connection is gone, and `run` notices it too
        finally:
            for kept in (self._channels, self._parts, self._open):
                kept.pop(channel, None)
            if writing:
                writing.cancel()
            if program:
                await program.close()
                log.info("Closed %s", agent.name)

    async def _write_all(self, program: Program, lines: asyncio.Queue[str]) -> None:
        while True:
            await program.write(await lines.get())

    async def _pass_on(self, channel: int, line: str) -> None:
        for start in range(0, len(line), LARGEST_PART):
            more = {"more": True} if start + LARGEST_PART < len(line) else {}
            await self._send(type="message", channel=channel, text=line[start : start + LARGEST_PART], **more)
