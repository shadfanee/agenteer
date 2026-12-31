"""A pretend agent, for trying the app without a real one."""

import asyncio
import re
from collections.abc import AsyncIterator

from agenteller.agents.agent import Agent


class PretendAgent(Agent):
    WAKING = 1.0  # seconds
    PER_WORD = 0.06

    async def start(self) -> None:
        self.set_state("waking")
        await asyncio.sleep(self.WAKING)
        self.set_state("ready")

    async def stop(self) -> None:
        self.set_state("offline")

    async def reply(self, chat_id: str, text: str) -> AsyncIterator[str]:
        quote = text if len(text) <= 300 else text[:300] + "…"
        answer = (
            f"Hi, I'm **{self.name}**, a pretend agent. You said:\n\n{quote}\n\n"
            "I can't really think, but this message went from your device to Agenteller, on to me, "
            "and back again one word at a time. The connection works!"
        )
        for word in re.findall(r"\S+\s*", answer):
            await asyncio.sleep(self.PER_WORD)
            yield word
