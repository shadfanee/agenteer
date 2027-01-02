"""Pastes the real line on this computer, chats with an agent through it, and removes everything again.

This isn't one of the normal tests, because it installs the connector for the current user. First build it, in the
connector folder: uv build --wheel && uv export --locked --no-dev --no-emit-project -o dist/requirements.txt
Then, in the server folder: uv run python tests/try_install.py
"""

import asyncio
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).parents[2] / "connector/src")]

from agenteller_connector import service, storage
from test_computers import AGENT, new_code, say, served

from agenteller import installer
from agenteller.agents.program import ProgramAgent
from agenteller.server import Host

IS_WINDOWS = sys.platform == "win32"


async def until(check, seconds=30):
    async with asyncio.timeout(seconds):
        while not (result := check()):
            await asyncio.sleep(0.05)
    return result


async def paste(line: str) -> str:
    shell = ["powershell", "-NoProfile", "-Command", line] if IS_WINDOWS else ["sh", "-c", line]
    done = await asyncio.to_thread(subprocess.run, shell, capture_output=True, text=True, check=False)
    print(done.stdout + done.stderr, flush=True)
    return done.stdout


async def connector(*arguments: str) -> str:
    python = storage.data_folder() / ("venv/Scripts/python.exe" if IS_WINDOWS else "venv/bin/python")
    command = [str(python), "-m", "agenteller_connector", *arguments]
    done = await asyncio.to_thread(subprocess.run, command, capture_output=True, text=True, check=True)
    return done.stdout


async def work(folder: Path) -> None:
    host = Host(folder / "data", 9000, "localhost:1")
    (folder / "agent.py").write_text(AGENT, encoding="utf-8")
    ProgramAgent.IDLE_TIME = 2
    async with served(host):
        began = time.monotonic()
        try:
            assert "Done." in await paste(installer_line(host))
            computer = host.database.one("SELECT id FROM computers")["id"]
            link = await until(lambda: host.computers.link(computer))
            print(f"Connected {time.monotonic() - began:.0f} s after pasting. {await connector('status')}")
            assert service.is_running()

            await connector("add", "Echo", sys.executable, str(folder / "agent.py"))
            await until(lambda: any(program.id == "echo" for program in host.computers.link(computer).programs))
            settings = {"computer": computer, "program": "echo", "folder": str(folder)}
            agents = [host.agents.add(f"Echo {number}", "program", settings) for number in range(2)]
            await until(lambda: all(host.agents.state(agent) == "ready" for agent in agents))
            answers = await asyncio.gather(*(say(host, agent, "slow", agent) for agent in agents))
            await until(lambda: all(host.agents.state(agent) == "asleep" for agent in agents))
            print("Two agents answered at the same time and fell asleep:", answers)
            assert await say(host, agents[0], "awake") == "awake"

            await connector("stop")
            await until(lambda: not host.computers.link(computer))
            assert not service.is_running()
            await connector("start")
            await until(lambda: host.computers.link(computer) not in (None, link))
            for _ in range(3):
                await until(lambda: host.agents.state(agents[0]) in ("ready", "asleep"))
                await say(host, agents[0], "awake")  # so that there is an agent to close
                link = host.computers.link(computer)
                await connector("start")  # as after an update, while it's running
                await until(lambda: host.computers.link(computer) not in (None, link))
            print("Stopped, started and restarted")
            await connector("remove", "Echo")

            await host.computers.remove(computer)
            await until(is_all_gone)
            print("Removed in Agenteller, and everything is gone from this computer")

            assert "Done." in await paste(installer_line(host))
            computer = host.database.one("SELECT id FROM computers")["id"]
            await until(lambda: host.computers.link(computer))
            await connector("stop")
            await until(lambda: not host.computers.link(computer))
            await host.computers.remove(computer)
            assert not is_all_gone()
            await connector("start")
            await until(is_all_gone)
            print("Removed while it was off, and everything is gone once it's back")

            assert "Done." in await paste(installer_line(host))
        finally:
            if storage.data_folder().exists():
                print(await connector("uninstall"))
        await until(is_all_gone)
        print("Uninstalled by hand, and everything is gone again")


def installer_line(host: Host) -> str:
    return installer.lines(host, f"localhost:{host.device_port}", new_code(host))["windows" if IS_WINDOWS else "unix"]


def is_all_gone() -> bool:
    files = storage.data_folder(), storage.folder(), Path.home() / ".local/bin/agenteller-connector"
    return not any(os.path.lexists(file) for file in files) and not service.is_running()


if storage.data_folder().exists() or storage.file().exists():
    sys.exit("The connector is already installed here, and this would remove it.")
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
    asyncio.run(asyncio.wait_for(work(Path(temporary)), 240))
