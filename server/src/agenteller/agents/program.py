"""An agent that a connector opens on its own computer, such as Gemini CLI. See computers.py.

It's only open while it's needed, because it can take a lot of memory. Then it's asleep, and the next message opens it again.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from agenteller.agents import options
from agenteller.agents.acp import AcpAgent
from agenteller.agents.agent import AgentProblem, Event, Request
from agenteller.agents.options import Options
from agenteller.agents.rpc import Pipe

if TYPE_CHECKING:
    from agenteller.computers import Computers


class ProgramAgent(AcpAgent):
    """`settings` has the `computer`, the `program` as that computer calls it, and the `folder` it works in."""

    def __init__(self, computers: "Computers", *rest) -> None:
        super().__init__(*rest)
        self._computers = computers
        self._is_asleep = False
        self._in_use = 0
        self._timer: asyncio.Task | None = None
        self._changing = asyncio.Lock()

    async def open(self) -> Pipe:
        return await self._computers.open(self.settings["computer"], self.settings["program"], self.settings["folder"])

    async def start(self) -> None:
        """Opens it once even if nobody has written yet, which shows whether it works."""
        await super().start()
        self._is_asleep, self._in_use = False, 0
        self._wait_for_idle()

    async def stop(self) -> None:
        if self._timer:
            self._timer.cancel()
        await super().stop()

    async def reply(self, request: Request) -> AsyncIterator[Event]:
        async with self._awake(), contextlib.aclosing(super().reply(request)) as events:
            async for event in events:
                yield event

    async def forget(self, chat_id: str) -> None:
        if self.sessions.get(chat_id):
            async with self._awake():
                await super().forget(chat_id)

    @contextlib.asynccontextmanager
    async def _awake(self) -> AsyncIterator[None]:
        """Keeps it open, for any number of chats at the same time."""
        self._in_use += 1
        if self._timer:
            self._timer.cancel()
        try:
            async with self._changing:
                if self._is_asleep:
                    await self._wake_up()
            yield
        finally:
            self._in_use -= 1
            if not self._in_use:
                self._wait_for_idle()

    async def _wake_up(self) -> None:
        self.set_state("waking")
        try:
            await super().start()
        except AgentProblem as problem:
            self.lost(str(problem))
            raise
        self._is_asleep = False
        self.set_state("ready")

    def options_changed(self) -> None:
        if self.state == "ready" and not self._in_use:
            self._wait_for_idle()

    def _wait_for_idle(self) -> None:
        if self._timer:
            self._timer.cancel()
        minutes = Options.of(self.settings).close_after
        self._timer = asyncio.create_task(self._fall_asleep(minutes * options.MINUTE)) if minutes else None

    async def _fall_asleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        self._timer = None  # from here on it isn't canceled halfway, and a new message waits until it's done
        async with self._changing:
            if not self._in_use and not self._is_asleep:
                self._is_asleep = True
                await super().stop()
                self.set_state("asleep")
