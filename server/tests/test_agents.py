"""What agents are given, and what happens when they fail. Uses an agent that does what the test tells it to."""

import time

import pytest
from test_devices import Phone, new_invite, phone  # noqa: F401

from agenteller.agents import registry
from agenteller.agents.agent import Agent, AgentProblem, Text, Turn
from agenteller.database import Database


class Scripted(Agent):
    def __init__(self, *args):
        super().__init__(*args)
        Scripted.latest = self

    async def start(self):
        Scripted.starts += 1
        if Scripted.start_problem:
            raise Scripted.start_problem

    async def stop(self):
        Scripted.stops += 1

    async def reply(self, request):
        Scripted.requests.append(request)
        yield Text("Answer to ")
        if Scripted.reply_problem:
            raise Scripted.reply_problem
        yield Text(request.text)

    async def forget(self, chat_id):
        Scripted.forgotten.append(chat_id)


@pytest.fixture(autouse=True)
def script(monkeypatch):
    Scripted.starts = Scripted.stops = 0
    Scripted.start_problem = Scripted.reply_problem = None
    Scripted.requests, Scripted.forgotten = [], []
    monkeypatch.setitem(registry.KINDS, "pretend", Scripted)
    monkeypatch.setattr(registry, "PAUSES", (0.01,))


@pytest.fixture
def agent(client):
    return client.post("/api/agents", json={"name": "Atlas", "connection": "pretend"}).json()["id"]


def wait_for(check):
    end = time.monotonic() + 3
    while not (result := check()):
        assert time.monotonic() < end, "It didn't happen"
        time.sleep(0.005)
    return result


def shown(client):
    return client.get("/api/state").json()["agents"][0]


def log_texts(client):
    return [entry["text"] for entry in client.get("/api/logs").json()["logs"]]


def finish(phone):  # noqa: F811
    done = phone.until("message_done")
    phone.next("chats")
    return done


def test_agents_get_the_history(phone):  # noqa: F811
    chat, first = phone.say("One")
    finish(phone)
    _, second = phone.say("Two", chat)
    reply = finish(phone)["message_id"]
    phone.send(type="retry", conversation_id=chat, message_id=reply)
    finish(phone)
    one, two, again = Scripted.requests
    assert (one.chat_id, one.message_id, one.text, one.history, one.is_retry) == (chat, first, "One", (), False)
    assert two.history == (Turn("user", "One"), Turn("agent", "Answer to One")) and two.message_id == second
    assert again.is_retry and (again.message_id, again.text, again.history) == (second, "Two", two.history)


def test_only_the_newest_part_of_a_long_chat_is_given(phone, monkeypatch):  # noqa: F811
    monkeypatch.setattr("agenteller.chats.store.LONGEST_MEMORY", 20)
    chat, _ = phone.say("x" * 15)
    finish(phone)
    phone.say("Two", chat)
    finish(phone)
    phone.say("Three", chat)
    finish(phone)
    assert Scripted.requests[-1].history == (Turn("user", "Two"), Turn("agent", "Answer to Two"))


def test_the_user_is_told_why_a_reply_failed(phone):  # noqa: F811
    Scripted.reply_problem = AgentProblem("The model is out of memory.")
    phone.say("Hi")
    done = finish(phone)
    assert (done["state"], done["reason"]) == ("failed", "The model is out of memory.")
    Scripted.reply_problem = RuntimeError("secret")
    phone.say("Hi")
    done = finish(phone)
    assert done["state"] == "failed" and "secret" not in done["reason"]


def test_agents_hear_about_deleted_chats(phone):  # noqa: F811
    chat, _ = phone.say("Hi")
    finish(phone)
    phone.send(type="delete", conversation_id=chat)
    phone.next("chats")
    wait_for(lambda: Scripted.forgotten == [chat])


def test_an_agent_that_cannot_start_is_tried_again(client):
    Scripted.start_problem = AgentProblem("Nothing answers at that address.")
    client.post("/api/agents", json={"name": "Atlas", "connection": "pretend"})
    wait_for(lambda: Scripted.starts > 3)
    atlas = shown(client)
    assert (atlas["isOn"], atlas["state"], atlas["problem"]) == (True, "offline", "Nothing answers at that address.")
    assert log_texts(client).count("Agent can't be reached") == 1  # not once for every try
    Scripted.start_problem = RuntimeError("secret")
    wait_for(lambda: "Something went wrong" in shown(client)["problem"])
    assert log_texts(client).count("Agent can't be reached") == 2
    Scripted.start_problem = None
    wait_for(lambda: shown(client)["state"] == "ready")
    assert shown(client)["problem"] == ""


def test_start_tries_again_at_once(client, monkeypatch):
    monkeypatch.setattr(registry, "PAUSES", (60,))
    Scripted.start_problem = AgentProblem("It's off.")
    agent = client.post("/api/agents", json={"name": "Atlas", "connection": "pretend"}).json()["id"]
    wait_for(lambda: shown(client)["problem"])
    Scripted.start_problem = None
    client.post(f"/api/agents/{agent}/start")
    wait_for(lambda: shown(client)["state"] == "ready")


def test_an_unreachable_agent_can_be_stopped(client):
    Scripted.start_problem = AgentProblem("It's off.")
    agent = client.post("/api/agents", json={"name": "Atlas", "connection": "pretend"}).json()["id"]
    wait_for(lambda: shown(client)["problem"])
    client.post(f"/api/agents/{agent}/stop")
    atlas, starts = shown(client), Scripted.starts
    assert (atlas["isOn"], atlas["problem"]) == (False, "")
    assert log_texts(client)[0] == "Agent stopped"
    time.sleep(0.05)
    assert Scripted.starts == starts


def test_a_lost_connection_comes_back(client, phone, monkeypatch):  # noqa: F811
    monkeypatch.setattr(registry, "PAUSES", (0.2,))
    client.portal.call(Scripted.latest.lost, "The connection broke.")
    assert phone.next("status")["agent_state"] == "offline"
    phone.say("Hi")
    refusal = phone.next("error")
    assert refusal["code"] == "agent_unavailable" and refusal["message"] == "Atlas can't be reached right now."
    assert phone.next("status")["agent_state"] == "ready"
    assert Scripted.starts == 2 and Scripted.stops == 1


def test_an_agent_gets_its_settings(client, host):
    async def add():
        return host.agents.add("Atlas", "pretend", {"url": "http://localhost:9300"})

    client.portal.call(add)
    assert Scripted.latest.settings == {"url": "http://localhost:9300"}


def test_agents_from_before_they_had_settings(tmp_path):
    old = Database(tmp_path / "old.db")
    old.connection.execute("INSERT INTO agents (id, name, path, connection) VALUES ('a', 'Atlas', 'atlas', 'pretend')")
    old.connection.execute("ALTER TABLE agents DROP COLUMN settings")
    old.connection.commit()
    assert Database(tmp_path / "old.db").one("SELECT settings FROM agents")["settings"] == "{}"
