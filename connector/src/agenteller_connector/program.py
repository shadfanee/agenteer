"""An agent that was opened here. Messages go through its stdin and stdout, one on each line."""

import asyncio
import contextlib
import json
import logging
import os
import signal
from collections import deque
from collections.abc import Awaitable, Callable
from pathlib import Path

from agenteller_connector.known import Found, search_path

LARGEST_LINE = 64_000_000  # bytes
STOP_TIME = 5  # seconds it has to end by itself
log = logging.getLogger(__name__)


class CantOpen(Exception):
    """The text is for the user."""


def choose_folder(agent: Found, folder: str) -> Path:
    """The chosen one, or an own one for the agent."""
    if not folder:
        own = Path.home() / "Agenteller" / agent.id
        try:
            own.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise CantOpen(f"The folder {own} couldn't be created.") from error
        return own
    chosen = Path(os.path.expanduser(folder))
    if not chosen.is_absolute():
        raise CantOpen("The folder has to start with / or ~.")
    if not chosen.is_dir():
        raise CantOpen(f"There is no folder {folder} on this computer.")
    return chosen.resolve()


class Program:
    def __init__(self, agent: Found, process: asyncio.subprocess.Process) -> None:
        self._agent, self._process = agent, process
        self._said: deque[str] = deque(maxlen=20)
        self._listening = asyncio.create_task(self._listen())
        self._ending = asyncio.create_task(self._clear_up())

    @classmethod
    async def open(cls, agent: Found, folder: Path) -> "Program":
        pipe = asyncio.subprocess.PIPE
        try:
            process = await asyncio.create_subprocess_exec(
                *agent.command, cwd=folder, env={**os.environ, "PATH": search_path(), **agent.variables},
                stdin=pipe, stdout=pipe, stderr=pipe, limit=LARGEST_LINE,
                start_new_session=True,  # so that everything it starts can be ended with it
            )  # fmt: skip
        except OSError as error:
            raise CantOpen(f"{agent.name} couldn't be started: {error.strerror}.") from error
        return cls(agent, process)

    async def write(self, line: str) -> None:
        """Does nothing once the program has ended, because `read_all` says so."""
        with contextlib.suppress(ConnectionError, RuntimeError):
            self._process.stdin.write(line.encode() + b"\n")
            await self._process.stdin.drain()

    async def read_all(self, take: Callable[[str], Awaitable[None]]) -> str:
        """Gives each message to `take`, until the program ends. Returns why it did."""
        while True:
            try:
                line = await self._process.stdout.readline()
            except ValueError:
                return f"{self._agent.name} sent a message that's too large."
            if not line:
                break
            try:
                is_message = isinstance(json.loads(line), dict)
            except (ValueError, RecursionError):
                is_message = False
            if is_message:
                await take(line.decode().strip())
            elif line.strip():
                log.info("%s wrote something that isn't a message", self._agent.name)
        await asyncio.wait([self._listening], timeout=1)
        code = self._process.returncode
        log.warning("%s stopped by itself (code %s). %s", self._agent.name, code, " | ".join(self._said))
        return f"{self._agent.name} stopped by itself. The connector's output says more."

    async def _listen(self) -> None:
        """Keeps the last of what it writes for people, which would block it otherwise."""
        while piece := await self._process.stderr.read(4096):
            self._said.extend(line[:300] for line in piece.decode(errors="replace").splitlines() if line.strip())

    async def _clear_up(self) -> None:
        """Waits until it ends, and then ends what it left running, which would keep its stdout open.

        `wait()` would wait for that too, so it can't be used here.
        """
        while self._process.returncode is None:
            await asyncio.sleep(0.1)
        self._signal(signal.SIGKILL)

    async def close(self) -> None:
        """Ends it and everything it started."""
        self._process.stdin.close()
        for ending in (None, signal.SIGTERM, signal.SIGKILL):
            if ending:
                self._signal(ending)
            done, _ = await asyncio.wait([self._ending], timeout=STOP_TIME)
            if done:
                break
        self._ending.cancel()
        self._listening.cancel()

    def _signal(self, ending: signal.Signals) -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self._process.pid, ending)
