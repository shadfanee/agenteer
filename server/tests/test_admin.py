import time

import pytest
from fastapi.routing import APIRoute

from agenteller import commands, settings
from agenteller.access import admin
from agenteller.console import create_console
from agenteller.database import Database

PASSWORD = "correct horse battery"


@pytest.fixture
def stranger(client):
    client.cookies.clear()
    return client


def set_up(client, host, code=None, username="admin", password=PASSWORD):
    code = code or admin.new_setup_code(host.database)
    return client.post("/api/setup", json={"code": code, "username": username, "password": password})


def sign_in(client, username="admin", password=PASSWORD):
    return client.post("/api/session", json={"username": username, "password": password})


def test_every_console_request_needs_a_session(stranger, host):
    routes = [route for route in create_console(host).routes if isinstance(route, APIRoute)]
    assert len(routes) > 10
    for route in routes:
        for method in route.methods:
            path = route.path.format(agent_id="1", device_id="1", photo_id="1", computer_id="1", program_id="1")
            assert stranger.request(method, path).status_code == 401, (method, path)
    stranger.cookies.set("agenteller_9000", "made-up")
    assert stranger.get("/api/state").status_code == 401


def test_the_setup_code_creates_the_admin_once(stranger, host):
    assert stranger.get("/api/session").json() == {"needsSetup": True, "isSignedIn": False}
    code = admin.new_setup_code(host.database)
    assert set_up(stranger, host, "WRONG-WRONG").status_code == 403
    assert set_up(stranger, host, code, password="short").status_code == 422
    assert set_up(stranger, host, code, username="  ").status_code == 422
    answer = set_up(stranger, host, f" {code.lower().replace('-', ' ')} ", username="Salem")
    assert answer.status_code == 204
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    assert stranger.get("/api/session").json() == {"needsSetup": False, "isSignedIn": True}
    assert stranger.get("/api/state").status_code == 200
    assert set_up(stranger, host, code).status_code == 409
    stranger.cookies.clear()
    assert sign_in(stranger).status_code == 403  # the username was changed
    assert sign_in(stranger, "salem").status_code == 204


def test_nobody_can_sign_in_before_the_setup(stranger):
    assert sign_in(stranger, "", "").status_code == 403


def test_a_new_setup_code_replaces_the_old_one(stranger, host):
    old = admin.new_setup_code(host.database)
    admin.new_setup_code(host.database)
    assert set_up(stranger, host, old).status_code == 403


def test_signing_out_ends_the_session_on_the_server(stranger, host):
    set_up(stranger, host)
    token = stranger.cookies["agenteller_9000"]
    assert stranger.delete("/api/session").status_code == 204
    assert "agenteller_9000" not in stranger.cookies
    stranger.cookies.set("agenteller_9000", token)
    assert stranger.get("/api/state").status_code == 401


def test_sessions_end(host, monkeypatch):
    database, start, real = host.database, time.time(), time.time
    token = admin.start_session(database)

    def after(hours):
        monkeypatch.setattr(time, "time", lambda: start + hours * 3600)
        return admin.is_signed_in(database, token)

    assert after(11) and after(22)  # being used keeps it going
    assert not after(35)
    monkeypatch.setattr(time, "time", real)
    token = admin.start_session(database)
    assert all(after(hours) for hours in range(0, 168, 11))
    assert not after(169)


def test_wrong_passwords_mean_waiting(stranger, host, monkeypatch):
    set_up(stranger, host)
    for _ in range(admin.Attempts.FREE):
        assert sign_in(stranger, password="wrong").status_code == 403
    refused = sign_in(stranger)  # even with the right one
    assert refused.status_code == 429 and refused.headers["retry-after"] == "1"
    assert stranger.get("/api/state").status_code == 200  # who is signed in already stays signed in
    later = time.monotonic() + 1.1
    monkeypatch.setattr(time, "monotonic", lambda: later)
    assert sign_in(stranger).status_code == 204
    logs = [entry["text"] for entry in stranger.get("/api/logs?kind=security").json()["logs"]]
    assert logs.count("Console sign-in failed") == admin.Attempts.FREE


def test_the_wait_grows_but_stays_short(monkeypatch):
    monkeypatch.setattr(time, "monotonic", lambda: 1000.0)
    attempts, waits = admin.Attempts(), []
    for _ in range(12):
        attempts.was_wrong()
        waits.append(attempts.wait())
    assert waits == [0, 0, 1, 2, 4, 8, 16, 30, 30, 30, 30, 30]


def test_secrets_are_only_kept_as_hashes(stranger, host):
    code = admin.new_setup_code(host.database)
    assert code.encode() not in bytes(host.database.meta("setup_code"))
    set_up(stranger, host, code)
    kept = str([tuple(row) for table in ("admin", "sessions") for row in host.database.all(f"SELECT * FROM {table}")])
    assert PASSWORD not in kept and stranger.cookies["agenteller_9000"] not in kept


def test_reset_login_signs_everyone_out_and_shows_a_new_code(capsys):
    settings.folder().mkdir(parents=True)
    database = Database(settings.folder() / "agenteller.db")
    token = admin.start_session(database)
    database.connection.execute("INSERT INTO admin VALUES (1, 'admin', 'a.b')")
    database.connection.commit()
    commands.reset_login()
    code = next(line.strip("| ") for line in capsys.readouterr().out.splitlines() if line.startswith("|") and "-" in line)
    assert admin.is_setup_code(database, code)
    assert not admin.exists(database) and not admin.is_signed_in(database, token)
