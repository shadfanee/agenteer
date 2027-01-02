"""What a computer gets when the line from the console is pasted there. tests/try_install.py does it for real."""

import asyncio
import subprocess

import pytest
from test_computers import new_code, served

from agenteller import installer


@pytest.fixture(autouse=True)
def built(tmp_path, monkeypatch):
    monkeypatch.setattr(installer, "FILES", tmp_path)
    (tmp_path / "agenteller_connector-1-py3-none-any.whl").write_bytes(b"wheel")
    (tmp_path / "requirements.txt").write_text("packages")


def curl(host, name, *options):
    pin = f"sha256//{installer._pin(host)}"
    command = ["curl", "-fsSk", "--pinnedpubkey", pin, *options, f"https://localhost:{host.device_port}/_connector/{name}"]
    return subprocess.run(command, capture_output=True, text=True, check=False)


def test_the_connector_is_given_out_while_a_code_waits(host):
    async def work():
        async with served(host):
            get = lambda *arguments: asyncio.to_thread(curl, host, *arguments)  # noqa: E731
            for name in ("install.sh", "install.ps1", "connector.whl", "requirements.txt"):
                assert "404" in (await get(name)).stderr
            new_code(host)
            script = (await get("install.sh")).stdout
            assert f"https://localhost:{host.device_port}/_connector" in script and "@" not in script.replace('"$@"', "")
            assert "agenteller_connector-1-py3-none-any.whl" in (await get("install.ps1")).stdout
            assert (await get("connector.whl")).stdout == "wheel" and (await get("requirements.txt")).stdout == "packages"
            assert "404" in (await get("install.sh", "-H", "Host: x'; rm -rf ~; '")).stderr
            assert "404" in (await get("other.sh")).stderr
            with host.database as db:
                db.execute("UPDATE computer_codes SET expires = 0")
            assert "404" in (await get("install.sh")).stderr

    asyncio.run(work())


def test_another_server_gives_nothing(host):
    async def work():
        async with served(host):
            new_code(host)
            answer = await asyncio.to_thread(curl, host, "install.sh", "--pinnedpubkey", "sha256//" + "A" * 43 + "=")
            assert answer.returncode and not answer.stdout

    asyncio.run(work())


def test_the_console_makes_the_lines(client, host, tmp_path):
    made = client.post("/api/computers/codes").json()
    assert made["here"]["unix"].endswith(f"https://localhost:{host.device_port}/_connector/install.sh | sh -s -- {made['code']}")
    assert "https://home.example.net:8443/_connector/install.ps1" in made["elsewhere"]["windows"]
    (tmp_path / "requirements.txt").unlink()
    assert client.post("/api/computers/codes").json()["here"] is None


def test_only_what_can_be_set_up_is(client):
    assert client.post("/api/computers/x/programs/claude/setup").status_code == 409
