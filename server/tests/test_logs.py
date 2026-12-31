import sqlite3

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
    old.execute("INSERT INTO agents (id, name, path, connection) VALUES ('a', 'Atlas', 'atlas', 'pretend')")
    events = ["Ready", "iPhone connected", "iPhone was removed", "A device wasn't let in", "Renamed to Not connected"]
    old.executemany("INSERT INTO logs (date, text, agent_id) VALUES ('2026-12-30T00:00:00Z', ?, 'a')", [[text] for text in events])
    old.commit()
    old.close()
    for _ in range(2):  # the second time there is nothing left to do
        database = Database(file)
        kinds = [row["kind"] for row in database.all("SELECT kind FROM logs ORDER BY id")]
        assert kinds == ["agent", "device", "device", "security", "agent"]
        database.connection.close()
