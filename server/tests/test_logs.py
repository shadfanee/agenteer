import sqlite3

import pytest
from test_devices import Phone, agent, new_invite, preview, refused  # noqa: F401

from agenteller.database import Database


def logs(client, **filters) -> dict:
    return client.get("/api/logs", params=filters).json()


def texts(page: dict) -> list[str]:
    return [entry["text"] for entry in page["logs"]]


def test_logs_come_in_pages(client, host):
    for number in range(60):
        host.database.log(f"Event {number}")
    first, last = logs(client), logs(client, page=3)
    assert (first["total"], len(first["logs"]), texts(first)[0]) == (60, 25, "Event 59")
    assert texts(last) == [f"Event {number}" for number in range(9, -1, -1)]
    assert logs(client, page=4)["logs"] == []
    assert len(client.get("/api/state").json()["logs"]) == 5


def test_logs_are_filtered(client, host):
    agent = client.post("/api/agents", json={"name": "Atlas", "connection": "pretend"}).json()["id"]
    client.put(f"/api/agents/{agent}/password", json={"password": "correct horse battery"})
    host.database.log("iPhone connected", agent, "device")
    host.database.log("100% of_it connected", None, "device")
    assert texts(logs(client, kind="security")) == ["Password set"]
    assert texts(logs(client, kind="device", agent=agent)) == ["iPhone connected"]
    assert texts(logs(client, search=" IPHONE ")) == ["iPhone connected"]
    assert texts(logs(client, search="0% of_")) == ["100% of_it connected"]
    assert logs(client, search="nothing like it")["total"] == 0


def test_bad_filters_are_refused(client):
    assert client.get("/api/logs", params={"page": 0}).status_code == 422
    assert client.get("/api/logs", params={"kind": "other"}).status_code == 422


def test_logs_from_before_they_had_a_kind(tmp_path):
    file = tmp_path / "old.db"
    Database(file).connection.close()
    old = sqlite3.connect(file)
    old.execute("ALTER TABLE logs DROP COLUMN kind")
    old.execute("ALTER TABLE logs DROP COLUMN detail")
    old.execute("INSERT INTO agents (id, name, path, connection) VALUES ('a', 'Atlas', 'atlas', 'pretend')")
    events = ["Ready", "iPhone connected", "iPhone was removed", "A device wasn't let in", "Renamed to Not connected"]
    old.executemany("INSERT INTO logs (date, text, agent_id) VALUES ('2026-12-30T00:00:00Z', ?, 'a')", [[text] for text in events])
    old.commit()
    old.close()
    for _ in range(2):  # the second time there is nothing left to do
        database = Database(file)
        kinds = [row["kind"] for row in database.all("SELECT kind FROM logs ORDER BY id")]
        assert kinds == ["agent", "device", "device", "security", "agent"]
        assert database.one("SELECT text FROM logs ORDER BY id")["text"] == "Agent is ready"
        database.connection.close()


def newest(client, count=1, **filters) -> list[tuple[str, str]]:
    return [(entry["text"], entry["detail"]) for entry in logs(client, **filters)["logs"][:count]]


def test_logs_say_how_a_device_was_added(client, host, agent):  # noqa: F811
    invite = new_invite(client, agent)["invite"]
    assert newest(client) == [("Invite created", "It adds one device and lasts 10 minutes.")]
    preview(client, host, agent, invite=invite)
    assert newest(client) == [
        ("A device looked at this agent", "From testclient, with a good invite. This doesn't add it yet.")
    ]
    with Phone(client, host, agent, invite=invite) as phone:
        phone.until("status")
        assert newest(client, 2) == [
            ("iPhone connected", "From testclient."),
            ("iPhone was added", "From testclient, with an invite."),
        ]
    assert ("iPhone disconnected", "It was connected for less than a minute.") in newest(client, 5)


@pytest.mark.parametrize(
    ("has_password", "extra", "reason"),
    [
        (False, {}, "It was never added, or it has been removed."),
        (False, {"password": "wrong horse battery"}, "It used a password, but this agent has none."),
        (True, {"password": "wrong horse battery"}, "The password was wrong."),
        (False, {"invite": "A" * 43}, "Its invite had expired, was already used, or was for another agent."),
    ],
)
def test_logs_say_why_a_device_was_not_let_in(client, host, agent, has_password, extra, reason):  # noqa: F811
    if has_password:
        client.put(f"/api/agents/{agent}/password", json={"password": "correct horse battery"})
    assert refused(client, host, agent, **extra)
    assert newest(client) == [("A device wasn't let in", f"From testclient. {reason}")]


def test_logs_show_addresses_without_an_agent_and_refused_devices(client, agent):  # noqa: F811
    for _ in range(10):
        with client.websocket_connect("ws://localhost:9000/nobody") as socket:
            socket.receive_json()
            socket.send_json({"type": "preview"})
            assert socket.receive_json()["code"] == "login_failed"
    refusal, attempt = newest(client, 2)
    assert refusal[0] == "testclient is refused for now"
    assert attempt[1] == "From testclient. It asked for “nobody”, but no agent has that address."


def test_logs_say_why_an_agent_stopped_or_changed(client, agent):  # noqa: F811
    client.post(f"/api/agents/{agent}/stop")
    assert newest(client) == [("Agent stopped", "It was stopped in the console.")]
    client.patch(f"/api/agents/{agent}", json={"name": "Hermes"})
    client.patch(f"/api/agents/{agent}", json={"name": "Hermes"})  # nothing changed
    assert newest(client, 2) == [
        ("Agent renamed to Hermes", "It was called Atlas. Its address stays the same."),
        ("Agent stopped", "It was stopped in the console."),
    ]
    assert logs(client, search="called atlas")["total"] == 2
