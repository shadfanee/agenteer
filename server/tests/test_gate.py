"""The limits for strangers, over real connections."""

import asyncio
import socket

import pytest
import uvicorn

from agenteller.access import gate, login
from agenteller.access.gate import Gate, group
from agenteller.commands import DeviceServer
from agenteller.server import create_device_app


def in_gate(host, work):
    """Runs `work(connect)` while the device port is open. `connect` returns whether the server keeps the connection."""

    async def run():
        listener = socket.create_server(("127.0.0.1", 0))
        listener.setblocking(False)
        config = uvicorn.Config(create_device_app(host), ssl_certfile=host.certificate.file, log_level="error")
        server = DeviceServer(config, host.gate, listener)
        serving = asyncio.create_task(server.serve())
        while not server.started:
            await asyncio.sleep(0.01)
        opened = []

        async def connect():
            reader, writer = await asyncio.open_connection(*listener.getsockname())
            opened.append(writer)
            return reader, writer

        try:
            await work(connect)
        finally:
            for writer in opened:
                writer.close()
            server.should_exit = True
            await serving

    asyncio.run(run())


async def is_open(reader) -> bool:
    try:
        async with asyncio.timeout(0.1):
            return await reader.read(1) != b""
    except TimeoutError:
        return True
    except ConnectionError:
        return False


def test_one_address_can_only_have_a_few_waiting(host):
    async def work(connect):
        visitors = [await connect() for _ in range(Gate.MOST_WAITING_EACH + 3)]
        assert [await is_open(reader) for reader, _ in visitors] == [True] * Gate.MOST_WAITING_EACH + [False] * 3
        visitors[0][1].close()
        await asyncio.sleep(0.1)
        assert await is_open((await connect())[0])  # there is room again

    in_gate(host, work)


def test_all_addresses_together_have_a_limit(host, monkeypatch):
    monkeypatch.setattr(Gate, "MOST_WAITING", 4)

    async def work(connect):
        assert [await is_open((await connect())[0]) for _ in range(6)] == [True] * 4 + [False] * 2

    in_gate(host, work)


def test_silent_visitors_are_thrown_out_but_not_those_logged_in(host, monkeypatch):
    monkeypatch.setattr(gate, "LOGIN_TIME", 0.5)

    async def work(connect):
        (silent, _), (known, writer) = await connect(), await connect()
        await asyncio.sleep(0.1)
        host.gate.logged_in(writer.get_extra_info("sockname"))
        assert await is_open(silent)
        await asyncio.sleep(0.6)
        assert not await is_open(silent)
        assert not host.gate._waiting

    in_gate(host, work)


def test_reconnecting_quickly_is_limited(host, monkeypatch):
    monkeypatch.setattr(Gate, "MOST_NEW_EACH", 5)
    monkeypatch.setattr(Gate, "PERIOD", 10**9)

    async def work(connect):
        results = []
        for _ in range(7):
            reader, writer = await connect()
            results.append(await is_open(reader))
            writer.close()
        assert results == [True] * 5 + [False] * 2

    in_gate(host, work)


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        ("203.0.113.7", "203.0.113.7"),
        ("::ffff:203.0.113.7", "203.0.113.7"),
        ("2001:db8:1:2:3:4:5:6", "2001:db8:1:2::/64"),
        ("fe80::1%eth0", "fe80::/64"),
        ("testclient", "testclient"),
    ],
)
def test_addresses_of_one_network_count_as_one(address, expected):
    assert group(address) == expected


def test_failures_cannot_fill_the_logs():
    failures = login.FailedLogins()
    allowed = [failures.may_log() for _ in range(100)]
    assert allowed.count(True) == login.FailedLogins.LOGGED_PER_HOUR


def test_the_data_folder_is_private(host, tmp_path):
    assert (tmp_path / "data").stat().st_mode & 0o777 == 0o700
