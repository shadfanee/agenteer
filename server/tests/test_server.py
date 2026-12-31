import socket

import pytest

from agenteller import commands, settings


def test_serves_the_console_and_its_port(client):
    assert client.get("/").text == "console"
    assert client.get("/api/server").json() == {"port": 9000}


def test_pages_without_a_file_are_drawn_in_the_browser(client):
    assert client.get("/agents/1/").text == "any page"
    assert client.get("/agents/1/settings/").status_code == 200


@pytest.mark.parametrize("path", ["/api/nothing", "/_app/missing", "/missing.js"])
def test_missing_files_are_not_found(client, path):
    assert client.get(path).status_code == 404


def test_refuses_other_host_names(client):
    assert client.get("/", headers={"host": "evil.example"}).status_code == 400


def test_refuses_changes_from_other_websites(client):
    new = {"name": "Atlas", "connection": "pretend"}
    assert client.post("/api/agents", json=new, headers={"origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/agents", json=new, headers={"origin": "http://localhost:9000"}).status_code == 201


def test_settings_are_saved():
    assert settings.load() is None
    settings.save(settings.Settings(9001, 9002))
    assert settings.load() == settings.Settings(9001, 9002)


def test_settings_from_before_devices_had_a_port():
    settings.folder().mkdir(parents=True)
    settings.settings_file().write_text('{"port": 9001}')
    assert settings.load() == settings.Settings(9001, settings.DEFAULT_DEVICE_PORT)


@pytest.mark.parametrize("text", ["", "abc", "80", "65536"])
def test_refuses_bad_ports(text):
    with pytest.raises(ValueError):
        settings.parse_port(text)


def test_setup_asks_again_when_the_port_is_taken(monkeypatch):
    with socket.socket() as taken, socket.socket() as other:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        other.bind(("127.0.0.1", 0))
        free = other.getsockname()[1]
        other.close()
        answers = iter(["nope", str(taken.getsockname()[1]), str(free)])
        monkeypatch.setattr("builtins.input", lambda _: next(answers))
        assert commands.ask_for_port("Which port?", 9000) == free
