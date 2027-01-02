"""The real connector and the real server, over a real connection, with a small agent at the end."""

import asyncio
import hashlib
import io
import json
import os
import socket
import subprocess
import sys
import tarfile
import time
from contextlib import asynccontextmanager

import pytest
import uvicorn
from agenteller_connector import adapters, connection, known, storage
from agenteller_connector.commands import read_code
from agenteller_connector.connection import NotLinked, Session, WrongServer, open_socket, stay_connected
from agenteller_connector.program import CantOpen, choose_folder
from device import Key

from agenteller.access import computers
from agenteller.agents import registry
from agenteller.agents.agent import AgentProblem, Request
from agenteller.agents.program import ProgramAgent
from agenteller.commands import DeviceServer
from agenteller.server import create_device_app

AGENT = '''
import json, os, subprocess, sys, time
def say(**message): print(json.dumps({"jsonrpc": "2.0", **message}), flush=True)
print("Welcome! This line isn't a message.", flush=True)
for line in sys.stdin:
    message = json.loads(line)
    method, params = message.get("method"), message.get("params", {})
    if method == "initialize": say(id=message["id"], result={"protocolVersion": 1})
    if method == "session/new": say(id=message["id"], result={"sessionId": "s"})
    if method != "session/prompt": continue
    text = params["prompt"][0]["text"]
    if text == "slow": time.sleep(0.5)
    if text == "die": sys.exit("oh no")
    if text == "where": text = os.getcwd()
    if text == "child": text = str(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"]).pid)
    if text.startswith("long"): text = str(len(text)) + "é" * 1_500_000
    say(method="session/update", params={"sessionId": "s", "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}})
    say(id=message["id"], result={"stopReason": "end_turn"})
'''


@pytest.fixture(autouse=True)
def this_computer(tmp_path, monkeypatch):
    """A home folder with one agent in it, and none of the real ones."""
    (tmp_path / "home").mkdir()
    for name in ("HOME", "USERPROFILE", "LOCALAPPDATA"):
        monkeypatch.setenv(name, str(tmp_path / "home"))
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(known, "AGENTS", ())
    monkeypatch.setattr(registry, "PAUSES", (0.05,))
    monkeypatch.setattr(connection, "PAUSES", (0.05,))
    monkeypatch.setattr(connection, "LOOK_AGAIN", 0.05)
    (tmp_path / "agent.py").write_text(AGENT, encoding="utf-8")
    offer(echo={"name": "Echo", "command": [sys.executable, str(tmp_path / "agent.py")]})


on_windows = sys.platform == "win32"


def offer(**agents):
    known.own_file().parent.mkdir(parents=True, exist_ok=True)
    known.own_file().write_text(json.dumps(agents))


@asynccontextmanager
async def served(host):
    listener = socket.create_server(("127.0.0.1", 0))
    listener.setblocking(False)
    host.device_port = listener.getsockname()[1]
    options = {"ssl_certfile": host.certificate.file, "log_level": "error", "ws_max_size": 1_000_000}
    server = DeviceServer(uvicorn.Config(create_device_app(host), **options), host.gate, listener)
    serving = asyncio.create_task(server.serve())
    while not server.started:
        await asyncio.sleep(0.01)
    try:
        yield
    finally:
        await host.agents.stop_all()
        server.should_exit = True
        await serving


async def until(check):
    async with asyncio.timeout(5):
        while not (result := check()):
            await asyncio.sleep(0.01)
    return result


def new_code(host):
    return computers.create_code(host.database, host.connector_addresses, host.certificate.fingerprint)


async def linked(host) -> storage.Link:
    link, secret = read_code(new_code(host))
    await Session(link).run(link.addresses[0], secret, lambda address: None, stays=False)
    storage.save(link)
    return link


@asynccontextmanager
async def connected(host):
    """A linked computer that is connected. Gives its ID."""
    link = await linked(host)
    running = asyncio.create_task(stay_connected(link, lambda address: None))
    computer = host.database.one("SELECT id FROM computers")["id"]
    await until(lambda: host.computers.link(computer))
    try:
        yield computer
    finally:
        await end(running)


async def end(running):
    running.cancel()
    await asyncio.gather(running, return_exceptions=True)


def add_agent(host, computer, folder=None, name="Echo"):
    folder = folder or os.environ["HOME"]
    return host.agents.add(name, "program", {"computer": computer, "program": "echo", "folder": folder})


async def say(host, agent, text, chat="c"):
    events = [event async for event in host.agents.running(agent).reply(Request(chat_id=chat, message_id="m", text=text))]
    return "".join(event.text for event in events)


def test_a_message_goes_to_the_agent_and_back(host, tmp_path):
    async def work():
        async with served(host), connected(host) as computer:
            agent = add_agent(host, computer)
            await until(lambda: host.agents.state(agent) == "ready")
            assert await say(host, agent, "Hello") == "Hello"
            assert await say(host, agent, "where") == str(tmp_path / "home")
            long = await say(host, agent, "long" + "ü" * 700_000)  # larger than one WebSocket message both ways
            assert long.startswith("700004é") and len(long) == 6 + 1_500_000

    asyncio.run(work())


def test_an_agent_that_ends_is_opened_again(host):
    async def work():
        async with served(host), connected(host) as computer:
            agent = add_agent(host, computer)
            await until(lambda: host.agents.state(agent) == "ready")
            with pytest.raises(AgentProblem):
                await say(host, agent, "die")
            await until(lambda: host.agents.state(agent) == "offline")
            await until(lambda: host.agents.state(agent) == "ready")

    asyncio.run(work())


def test_stopping_an_agent_ends_everything_it_started(host):
    async def work():
        async with served(host), connected(host) as computer:
            agent = add_agent(host, computer)
            await until(lambda: host.agents.state(agent) == "ready")
            child = int(await say(host, agent, "child"))
            assert not is_gone(child)
            await host.agents.stop(agent)
            await until(lambda: is_gone(child))

    asyncio.run(work())


def is_gone(process):
    if on_windows:
        command = ["tasklist", "/NH", "/FI", f"PID eq {process}"]
        return str(process) not in subprocess.run(command, capture_output=True, text=True, check=True).stdout
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(process)], capture_output=True, text=True, check=False).stdout
    return not state.strip() or state.startswith("Z")


def test_agents_come_back_with_their_computer(host):
    async def work():
        async with served(host):
            async with connected(host) as computer:
                agent = add_agent(host, computer)
                await until(lambda: host.agents.state(agent) == "ready")
            await until(lambda: "isn't connected" in host.agents.problem(agent))
            running = asyncio.create_task(stay_connected(storage.load(), lambda address: None))
            await until(lambda: host.agents.state(agent) == "ready")
            await end(running)

    asyncio.run(work())


def test_a_bad_folder_is_explained(host, tmp_path):
    async def work():
        async with served(host), connected(host) as computer:
            missing = str(tmp_path / "missing")
            agent = add_agent(host, computer, missing)
            await until(lambda: host.agents.problem(agent) == f"There is no folder {missing} on this computer.")

    asyncio.run(work())
    agent = known.find_all()[0]
    for folder in ("project", ""):
        with pytest.raises(CantOpen):
            choose_folder(agent, folder)
    assert not (tmp_path / "home/Agenteller").exists()
    assert choose_folder(agent, str(tmp_path)) == tmp_path


def test_the_server_can_only_choose_agents_from_the_list(host):
    async def work():
        async with served(host), connected(host) as computer:
            for program in ("sh", "/bin/sh", "echo; id"):
                with pytest.raises(AgentProblem, match="doesn't have that agent"):
                    await host.computers.open(computer, program, "")

    asyncio.run(work())


def test_several_agents_work_at_the_same_time(host):
    async def work():
        async with served(host), connected(host) as computer:
            agents = [add_agent(host, computer, name=f"Echo {number}") for number in range(4)]
            await until(lambda: all(host.agents.state(agent) == "ready" for agent in agents))
            began = time.monotonic()
            answers = await asyncio.gather(*(say(host, agent, "slow", agent) for agent in agents))
            assert answers == ["slow"] * 4 and time.monotonic() - began < 1.2  # one after the other takes 2 seconds

    asyncio.run(work())


def test_it_sleeps_when_idle_and_wakes_for_a_message(host, monkeypatch):
    monkeypatch.setattr(ProgramAgent, "IDLE_TIME", 0.2)

    async def work():
        async with served(host), connected(host) as computer:
            agent = add_agent(host, computer)
            await until(lambda: host.agents.state(agent) == "asleep")
            assert not host.computers.link(computer)._channels
            assert await asyncio.gather(say(host, agent, "slow", "a"), say(host, agent, "two", "b")) == ["slow", "two"]
            assert host.agents.state(agent) == "ready" and len(host.computers.link(computer)._channels) == 1
            await until(lambda: host.agents.state(agent) == "asleep")

    asyncio.run(work())


def test_a_sleeping_agent_notices_that_its_computer_is_gone(host, monkeypatch):
    monkeypatch.setattr(ProgramAgent, "IDLE_TIME", 0.1)

    async def work():
        async with served(host):
            async with connected(host) as computer:
                agent = add_agent(host, computer)
                await until(lambda: host.agents.state(agent) == "asleep")
            await until(lambda: "isn't connected" in host.agents.problem(agent))

    asyncio.run(work())


def test_the_folder_can_be_changed(host, tmp_path):
    async def work():
        async with served(host), connected(host) as computer:
            agent = add_agent(host, computer)
            await until(lambda: host.agents.state(agent) == "ready")
            await host.agents.change_settings(agent, host.agents.settings(agent) | {"folder": str(tmp_path)})
            await until(lambda: host.agents.state(agent) == "ready")
            assert await say(host, agent, "where") == str(tmp_path)

    asyncio.run(work())


def test_own_agents_can_be_added_and_removed():
    known.add_own("My Shell", ["sh", "-c", "true"])
    assert [(agent.id, agent.name) for agent in known.find_all()] == [("echo", "Echo"), ("my-shell", "My Shell")]
    for name, command in (("Other", ["not-installed"]), ("Other", []), ("!", ["sh"])):
        with pytest.raises(storage.Unusable):
            known.add_own(name, command)
    assert known.remove_own("my shell") and not known.remove_own("my shell")
    assert [agent.id for agent in known.find_all()] == ["echo"]


def test_no_empty_list_is_left_behind():
    known.remove_own("echo")
    assert not known.own_file().exists()


def test_a_missing_adapter_is_downloaded_and_checked(host, tmp_path, monkeypatch):
    content = f"#!{sys.executable}\n{AGENT}".encode()
    with tarfile.open(tmp_path / "adapter.tar.gz", "w:gz") as archive:
        for name, data in {"thing-acp.exe" if on_windows else "thing-acp": content, "other": b"not wanted"}.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    right = hashlib.sha256((tmp_path / "adapter.tar.gz").read_bytes()).hexdigest()

    def offer_checksum(checksum):
        kinds = {adapters.this_computer(): ("adapter.tar.gz", checksum)}
        adapter = adapters.Adapter("thing-acp", "1", tmp_path.as_uri() + "/", kinds)
        monkeypatch.setattr(adapters, "ADAPTERS", {"thing": adapter})
        monkeypatch.setattr(known, "ADAPTERS", adapters.ADAPTERS)
        return adapter.file

    monkeypatch.setattr(known, "AGENTS", (known.Known("thing", "Thing", ("thing-acp",), sys.executable),))
    offer()

    async def work():
        async with served(host), connected(host) as computer:
            link = host.computers.link(computer)
            assert link.programs[0].can_set_up and "needs its adapter" in link.programs[0].problem
            await link.set_up("thing")
            await until(lambda: "wasn't the expected file" in link.programs[0].problem)
            assert not file.exists() and not list(file.parent.parent.iterdir())
            offer_checksum(right)
            await link.set_up("thing")
            await until(lambda: not link.programs[0].problem)
            assert file.exists() and [other.name for other in file.parent.iterdir()] == [file.name]
            if not on_windows:  # where a script can't be opened like a program
                settings = {"computer": computer, "program": "thing", "folder": os.environ["HOME"]}
                agent = host.agents.add("Thing", "program", settings)
                await until(lambda: host.agents.state(agent) == "ready")

    file = offer_checksum("0" * 64)
    asyncio.run(work())


def test_only_one_connector_runs():
    lock = storage.only_one()
    assert lock and not storage.only_one()
    lock.close()
    assert storage.only_one()


def test_new_agents_are_noticed(host):
    async def work():
        async with served(host), connected(host) as computer:
            offer(atlas={"name": "Atlas", "command": ["not-installed"]}, sh={"name": "Shell", "command": ["sh"]})
            await until(lambda: [program.id for program in host.computers.link(computer).programs] == ["sh"])

    asyncio.run(work())


def test_a_code_works_once(host):
    async def work():
        async with served(host):
            code = new_code(host)
            for is_first in (True, False):
                link, secret = read_code(code)
                session = Session(link).run(link.addresses[0], secret, lambda address: None, stays=False)
                if is_first:
                    await session
                else:
                    with pytest.raises(NotLinked):
                        await session

    asyncio.run(work())
    assert host.database.one("SELECT COUNT(*) AS n FROM computers")["n"] == 1


def test_an_expired_code_is_refused(host, monkeypatch):
    async def work():
        async with served(host):
            link, secret = read_code(new_code(host))
            monkeypatch.setattr(time, "time", lambda now=time.time(): now + computers.LIFETIME + 1)
            with pytest.raises(NotLinked):
                await Session(link).run(link.addresses[0], secret, lambda address: None, stays=False)

    asyncio.run(work())


def test_another_server_is_sent_nothing(host):
    async def work():
        async with served(host):
            with pytest.raises(WrongServer):
                await open_socket(f"localhost:{host.device_port}", b"x" * 32)

    asyncio.run(work())


def test_a_removed_computer_is_disconnected_and_stays_out(host):
    async def work():
        async with served(host):
            link = await linked(host)
            running = asyncio.create_task(stay_connected(link, lambda address: None))
            computer = host.database.one("SELECT id FROM computers")["id"]
            await until(lambda: host.computers.link(computer))
            await host.computers.remove(computer)
            async with asyncio.timeout(5):
                with pytest.raises(NotLinked):
                    await running

    asyncio.run(work())


def test_the_connector_learns_new_addresses(host):
    async def work():
        async with served(host), connected(host):
            await host.set_address("new.example.net:8443")
            await until(lambda: "new.example.net:8443" in storage.load().addresses)

    asyncio.run(work())


def test_a_wrong_address_is_skipped(host):
    async def work():
        async with served(host):
            link = await linked(host)
            link.addresses = ["127.0.0.1:1", f"localhost:{host.device_port}"]
            found = asyncio.Queue()
            running = asyncio.create_task(stay_connected(link, found.put_nowait))
            async with asyncio.timeout(5):
                assert await found.get() == f"localhost:{host.device_port}"
            await end(running)

    asyncio.run(work())


def test_a_devices_key_is_no_computers_key(client, host):
    """And the other way around, because they sign different words."""
    with client.websocket_connect("ws://localhost:9000/_connector") as socket:
        nonce = socket.receive_json()["nonce"]
        secret = json.loads(connection.from_base64url(new_code(host)))["secret"]
        socket.send_json(Key().login(nonce, host.certificate.fingerprint, invite=secret))
        assert socket.receive_json() == {"type": "error", "code": "login_failed"}
    assert "signature was wrong" in client.get("/api/state").json()["logs"][0]["detail"]


def test_the_console_only_adds_agents_that_are_offered(client, host):
    assert client.post("/api/computers/codes").json()["lifetime"] == 600
    new = {"name": "Echo", "connection": "program", "program": {"computer": "made-up", "program": "echo", "folder": "/"}}
    assert client.post("/api/agents", json=new).status_code == 422
    assert client.post("/api/agents", json={"name": "Echo", "connection": "program"}).status_code == 422
    assert client.delete("/api/computers/made-up").status_code == 404
    assert client.get("/api/state").json()["computers"] == []


@pytest.mark.skipif(on_windows, reason="npm puts programs elsewhere there")
def test_programs_next_to_node_are_found(tmp_path, monkeypatch):
    """Node can be linked into a folder of its own, while npm puts programs next to the real one."""
    (tmp_path / "node/bin").mkdir(parents=True), (tmp_path / "bin").mkdir()
    for program in ("node", "atlas"):
        (tmp_path / "node/bin" / program).touch(0o755)
    (tmp_path / "bin/node").symlink_to(tmp_path / "node/bin/node")
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    offer(atlas={"name": "Atlas", "command": ["atlas"]})
    assert known.find_all()[0].command == (str(tmp_path / "node/bin/atlas"),)


@pytest.mark.skipif(on_windows, reason="the user's folder is private as a whole there")
def test_the_key_is_private(host):
    link, _ = read_code(new_code(host))
    storage.save(link)
    assert storage.file().stat().st_mode & 0o777 == 0o600
    assert storage.folder().stat().st_mode & 0o777 == 0o700
    assert storage.load() == link
    assert storage.forget() and storage.load() is None
