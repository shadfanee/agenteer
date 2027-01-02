"""An agent that was opened here. Messages go through its stdin and stdout, one on each line."""

import asyncio
import contextlib
import json
import logging
import os
import signal
import subprocess
import sys
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from pathlib import Path

from agenteller_connector.known import Known, search_path

if sys.platform == "win32":
    from agenteller_connector.windows import Job

LARGEST_LINE = 64_000_000  # bytes
STOP_TIME = 5  # seconds it has to end by itself
TEXT = {"PYTHONUTF8": "1"} if sys.platform == "win32" else {}
"""Messages are in UTF-8, but programs written in Python expect another encoding on Windows."""
log = logging.getLogger(__name__)


class CantOpen(Exception):
    """The text is for the user."""


def choose_folder(agent: Known, folder: str) -> Path:
    """Has to be there already, because the connector never makes one."""
    if not folder:
        raise CantOpen(f"{agent.name} has no folder to work in yet. Choose one in Agenteller, under Connection.")
    chosen = Path(os.path.expanduser(folder))
    if not chosen.is_absolute():
        raise CantOpen("Enter the whole folder, such as ~/projects/website.")
    if not chosen.is_dir():
        raise CantOpen(f"There is no folder {folder} on this computer.")
    return chosen.resolve()


class Program:
    def __init__(self, agent: Known, process: asyncio.subprocess.Process) -> None:
        self._agent, self._process = agent, process
        self._job = Job(process.pid) if sys.platform == "win32" else None
        self._said: deque[str] = deque(maxlen=20)
        self._listening = asyncio.create_task(self._listen())
        self._ending = asyncio.create_task(self._clear_up())

    @classmethod
    async def open(cls, agent: Known, folder: Path, session: str = "") -> "Program":
        """`session` is an earlier one of the agent's own, if it can continue those."""
        command = agent.command
        if session and agent.resume:
            try:
                command = (*command, agent.resume, str(uuid.UUID(session)))  # so that it can't be another option
            except ValueError as error:
                raise CantOpen(f"{agent.name} has no such chat.") from error
        pipe = asyncio.subprocess.PIPE
        try:
            process = await asyncio.create_subprocess_exec(
                *command, cwd=folder, env={**os.environ, **TEXT, "PATH": search_path()},
                stdin=pipe, stdout=pipe, stderr=pipe, limit=LARGEST_LINE,
                start_new_session=True,  # so that everything it starts can be ended with it
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )  # fmt: skip
        except OSError as error:
            raise CantOpen(f"{agent.name} couldn't be started: {error.strerror}.") from error
        try:
            return cls(agent, process)
        except OSError as error:  # only on Windows, such as when it has already ended
            with contextlib.suppress(ProcessLookupError):
                process.kill()
            raise CantOpen(f"{agent.name} stopped right away.") from error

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
        self._end_all()

    async def close(self) -> None:
        """Ends it and everything it started."""
        self._process.stdin.close()
        for end in (None, self._ask_to_end, self._end_all):
            if end:
                end()
            done, _ = await asyncio.wait([self._ending], timeout=STOP_TIME)
            if done:
                break
        self._ending.cancel()
        self._listening.cancel()

    def _ask_to_end(self) -> None:
        if self._job:
            self._job.end()  # Windows can't ask
        else:
            self._signal(signal.SIGTERM)

    def _end_all(self) -> None:
        if self._job:
            self._job.end()
        else:
            self._signal(signal.SIGKILL)

    def _signal(self, ending: signal.Signals) -> None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(self._process.pid, ending)
