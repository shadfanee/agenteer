"""Chats with the real Claude Code on this computer, through the real connector. It uses your account a little.

In the server folder: uv run python tests/try_claude.py
"""

import asyncio
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[2] / "connector/src")]

from test_claude import Use
from test_computers import connected, served

from agenteller.agents.agent import Notice
from agenteller.agents.options import Options
from agenteller.agents import options
from agenteller.server import Host


async def until(check):
    async with asyncio.timeout(30):
        while not check():
            await asyncio.sleep(0.05)


def sleeps() -> bool:
    """Whether the long background task is running."""
    return subprocess.run(["pgrep", "-fx", "sleep 4321"], capture_output=True, check=False).returncode == 0


async def work(folder: Path) -> None:
    os.environ["XDG_CONFIG_HOME"] = str(folder / "config")
    host = Host(folder / "data", 9000, "localhost:1")
    (folder / "work").mkdir()
    options.MINUTE = 0.3
    async with served(host), connected(host) as computer:
        use = Use(host, computer)
        await until(lambda: use.state == "ready")
        await host.agents.change_settings(use.agent_id, host.agents.settings(use.agent_id) | {"folder": str(folder / "work")})
        await until(lambda: use.state == "ready")

        async def write() -> str:
            events = [event async for event in use.reply("Use the Write tool to create x.txt with the text hi. Only try once.", "c")]
            return next(event.text for event in events if isinstance(event, Notice))

        async def stop() -> str:
            reply = use.reply("Count from 1 to 400, one number on each line.", "d")
            await anext(reply)
            await reply.aclose()
            return await use.say("Reply with just: stopped", "d")

        remember = use.say("My word is teal. Reply with just: ok"), use.say("My word is red. Reply with just: ok", "b")
        print(await asyncio.gather(*remember, write(), stop()))
        assert not (folder / "work/x.txt").exists()
        await until(lambda: use.state == "asleep")
        question = "What is my word? Reply with just the word."
        words = await asyncio.gather(use.say(question), use.say(question, "b"))
        print("After sleeping:", words)
        print(await use.say("Run exactly `sleep 14` with the Bash tool and run_in_background set to true. Then reply with just: started", "e"))
        if use.agent._open["e"].has_tasks:  # your own settings may not allow it
            await asyncio.sleep(9)  # three times as long as it takes to fall asleep
            assert use.state == "ready"
            await until(lambda: use.state == "asleep")
            print("It stayed open for its background task, and closed after that")
            use.host.agents.change_options(use.agent_id, Options(waits_for_tasks=False))
            await use.say("Do the same again, but with `sleep 4321`.", "e")
            assert sleeps()
            await until(lambda: use.state == "asleep")
            await until(lambda: not sleeps())
            print("Without waiting, closing it also stopped the background task")
        else:
            print("The background task was not allowed, so that part was not tried")
        assert [word.strip(" .").lower() for word in words] == ["teal", "red"]


with tempfile.TemporaryDirectory() as temporary:
    asyncio.run(asyncio.wait_for(work(Path(temporary)), 100))
