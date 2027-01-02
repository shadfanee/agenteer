"""Agents that speak the Agent Client Protocol, with a fake one on the other end. Its messages follow the specification."""

import asyncio

import pytest
from test_agents import finish, shown, wait_for
from test_devices import Phone, new_invite

from agenteller.agents import registry
from agenteller.agents.acp import AcpAgent
from agenteller.agents.options import Options
from agenteller.agents.rpc import Pipe, PipeClosed
from agenteller.database import Database


class FakePipe(Pipe):
    """The fake agent. What it says to a prompt is a list of updates, requests and, at the end, how it stops."""

    folder = "/home/me/project"

    def __init__(self, fake):
        self.fake, self.waiting, self.cancelled = fake, asyncio.Queue(), set()
        self.tasks = []

    async def receive(self):
        message = await self.waiting.get()
        if isinstance(message, str):
            raise PipeClosed(message)
        return message

    async def close(self):
        self.fake.closes += 1

    async def send(self, message):
        fake, method, params = self.fake, message.get("method"), message.get("params", {})
        if not method:
            fake.answers.append(message)
            return
        fake.seen.append((method, params))
        if method == "session/cancel":
            self.cancelled.add(params["sessionId"])
        elif method == "session/prompt":
            self.tasks.append(asyncio.create_task(self.talk(message["id"], params["sessionId"])))
        elif error := fake.errors.get(method):
            self.put(id=message["id"], error=error)
        elif method not in fake.silent:
            if method == "session/load":
                self.update(params["sessionId"], sessionUpdate="agent_message_chunk", content={"type": "text", "text": "OLD"})
            results = {"initialize": fake.hello, "session/new": {"sessionId": f"s{sum(m == method for m, _ in fake.seen)}"}}
            self.put(id=message["id"], result=results.get(method, {}))

    def put(self, **message):
        self.waiting.put_nowait({"jsonrpc": "2.0", **message})

    def update(self, session, **update):
        self.put(method="session/update", params={"sessionId": session, "update": update})

    async def talk(self, request_id, session):
        for step in list(self.fake.script):
            if step == "hang":
                while session not in self.cancelled or self.fake.is_stubborn:
                    await asyncio.sleep(0.005)
                self.cancelled.discard(session)
                self.update(session, **say("too late"))
                return self.put(id=request_id, result={"stopReason": "cancelled"})
            if step == "crash":
                return self.waiting.put_nowait("The program ended.")
            if isinstance(step, str):
                return self.put(id=request_id, result={"stopReason": step})
            if "code" in step:
                return self.put(id=request_id, error=step)
            if "method" in step:
                self.put(id="ask", method=step["method"], params={"sessionId": session, **step["params"]})
            else:
                self.update(session, **step)


def say(text, message_id=None):
    return {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}, "messageId": message_id}


TOOL = {"sessionUpdate": "tool_call", "toolCallId": "t", "title": "Read a file"}
PERMISSION = {
    "method": "session/request_permission",
    "params": {
        "toolCall": {"toolCallId": "t", "title": "Delete everything"},
        "options": [
            {"optionId": "yes", "name": "Yes", "kind": "allow_once"},
            {"optionId": "no", "name": "No", "kind": "reject_once"},
        ],
    },
}


class Fake:
    def __init__(self):
        self.hello = {"protocolVersion": 1, "agentCapabilities": {}}
        self.script = [say("Hel"), say("lo"), "end_turn"]
        self.errors, self.silent, self.seen, self.answers, self.closes, self.is_stubborn = {}, set(), [], [], 0, False

    def can(self, load=False, **abilities):
        self.hello["agentCapabilities"] = {"loadSession": load, "sessionCapabilities": abilities}

    def methods(self):
        return [method for method, _ in self.seen if method != "initialize"]

    def prompts(self):
        return [(p["sessionId"], p["prompt"][0]["text"]) for method, p in self.seen if method == "session/prompt"]


@pytest.fixture
def fake(monkeypatch):
    fake = Fake()

    class FakeAgent(AcpAgent):
        async def open(self):
            fake.pipe = FakePipe(fake)
            return fake.pipe

    monkeypatch.setitem(registry.KINDS, "pretend", FakeAgent)
    monkeypatch.setattr(registry, "PAUSES", (0.01,))
    return fake


@pytest.fixture
def agent(client, fake):
    return client.post("/api/agents", json={"name": "Atlas", "connection": "pretend"}).json()["id"]


class AcpPhone(Phone):
    def ask(self, text="Hi", chat=None):
        """Returns the chat, the text of the reply, and how it ended."""
        chat, _ = self.say(text, chat)
        return chat, *self.read()

    def read(self):
        reply, self.notices = "", []
        while (message := self.socket.receive_json())["type"] != "message_done":
            reply += message["text"] if message["type"] == "token" else ""
            self.notices += [message] if message["type"] == "notice" else []
        self.next("chats")
        return reply, message


@pytest.fixture
def phone(client, host, agent):
    wait_for(lambda: shown(client)["state"] == "ready")
    with AcpPhone(client, host, agent, invite=new_invite(client, agent)["invite"]) as phone:
        phone.next("hello"), phone.next("chats"), phone.next("status")
        yield phone


def restart(client, phone, agent):
    client.post(f"/api/agents/{agent}/stop")
    client.post(f"/api/agents/{agent}/start")
    while phone.next("status")["agent_state"] != "ready":
        pass


def test_a_chat_is_one_session(phone, fake):
    chat, text, done = phone.ask("Hi")
    assert (text, done["state"]) == ("Hello", "done")
    phone.ask("More", chat)
    phone.ask("Other")
    assert fake.methods() == ["session/new", "session/prompt", "session/prompt", "session/new", "session/prompt"]
    assert fake.prompts() == [("s1", "Hi"), ("s1", "More"), ("s2", "Other")]
    assert fake.seen[1][1] == {"cwd": "/home/me/project", "mcpServers": []}


def test_offers_the_agent_nothing_on_this_computer(phone, fake):
    hello = fake.seen[0][1]
    assert hello["protocolVersion"] == 1 and hello["clientCapabilities"] == {} and hello["clientInfo"]["name"] == "agenteller"
    fake.script = [{"method": "fs/read_text_file", "params": {"path": "/etc/passwd"}}, say("ok"), "end_turn"]
    phone.ask()
    assert fake.answers[0]["id"] == "ask" and fake.answers[0]["error"]["code"] == -32601


def test_only_shows_what_the_agent_says(phone, fake):
    thought = {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "hmm"}}
    image = {"sessionUpdate": "agent_message_chunk", "content": {"type": "image", "data": ""}}
    fake.script = [thought, say("Looking."), TOOL, {"sessionUpdate": "new_kind"}, image, say("Found"), say(" it."), "end_turn"]
    assert phone.ask()[1] == "Looking.\n\nFound it."
    fake.script = [say("One", "a"), say(" two", "a"), say("Three", "b"), "end_turn"]
    assert phone.ask()[1] == "One two\n\nThree"


def test_refuses_permissions_and_says_so_once(phone, fake):
    fake.script = [PERMISSION, PERMISSION, say("I couldn't."), "end_turn"]
    chat, text, done = phone.ask()
    assert [answer["result"]["outcome"] for answer in fake.answers] == [{"outcome": "selected", "optionId": "no"}] * 2
    assert done["state"] == "done" and text == "I couldn't."
    (notice,) = phone.notices
    assert notice["conversation_id"] == chat and "Delete everything" in notice["text"]


def test_never_picks_an_option_that_allows(phone, fake):
    allow = [{"optionId": "yes", "name": "Yes", "kind": "allow_once"}, {"optionId": "never", "name": "Never", "kind": "reject_always"}]
    fake.script = [{**PERMISSION, "params": {**PERMISSION["params"], "options": allow}}, say("ok"), "end_turn"]
    phone.ask()
    assert fake.answers[0]["result"] == {"outcome": {"outcome": "cancelled"}}


def test_stopping_a_reply(phone, fake):
    fake.script = [say("Hel"), "hang"]
    chat, _ = phone.say("Hi")
    reply = phone.until("token")["message_id"]
    phone.send(type="cancel", conversation_id=chat, message_id=reply)
    assert phone.read()[1]["state"] == "stopped"
    fake.script = [say("Fine"), "end_turn"]
    assert phone.ask("Go on", chat)[1] == "Fine"  # without what the agent still said after it was stopped
    assert fake.methods() == ["session/new", "session/prompt", "session/cancel", "session/prompt"]


def test_an_agent_that_does_not_stop(phone, fake, monkeypatch):
    monkeypatch.setattr("agenteller.agents.acp.STOP_TIME", 0.05)
    fake.script, fake.is_stubborn = [say("Hel"), "hang"], True
    chat, _ = phone.say("Hi")
    phone.send(type="cancel", conversation_id=chat, message_id=phone.until("token")["message_id"])
    phone.read()
    _, _, done = phone.ask("Go on", chat)
    assert done["state"] == "failed" and "still busy" in done["reason"]


@pytest.mark.parametrize(("abilities", "method"), [({"resume": {}, "load": True}, "session/resume"), ({"load": True}, "session/load")])
def test_opens_chats_again_after_a_restart(client, phone, agent, fake, abilities, method):
    fake.can(**abilities)
    chat, _, _ = phone.ask("Hi")
    restart(client, phone, agent)
    _, text, _ = phone.ask("More", chat)
    assert text == "Hello"  # without the old messages that `load` sends again
    assert fake.methods() == ["session/new", "session/prompt", method, "session/prompt"]
    assert fake.prompts()[-1] == ("s1", "More")


@pytest.mark.parametrize("fails", [False, True])
def test_tells_a_new_session_what_was_said(client, phone, agent, fake, fails):
    fake.can(load=fails)
    fake.errors = {"session/load": {"code": -32002, "message": "Gone"}} if fails else {}
    chat, _, _ = phone.ask("Hi")
    restart(client, phone, agent)
    phone.ask("More", chat)
    session, prompt = fake.prompts()[-1]
    assert session == "s2" and "User: Hi\n\nYou: Hello" in prompt and prompt.endswith("More")
    phone.ask("Again", chat)
    assert fake.prompts()[-1] == ("s2", "Again")


def test_retry(phone, fake):
    chat, _, done = phone.ask("Hi")
    phone.send(type="retry", conversation_id=chat, message_id=done["message_id"])
    assert phone.read()[1]["state"] == "done"
    session, prompt = fake.prompts()[-1]
    assert session == "s1" and prompt != "Hi" and prompt.endswith("Hi")


def test_deleted_chats_are_deleted_in_the_agent(phone, fake):
    fake.hello["agentCapabilities"] = {}
    chat, _, _ = phone.ask()
    phone.send(type="delete", conversation_id=chat)
    phone.next("chats")
    phone.ask("Other")
    assert "session/delete" not in fake.methods()  # it can't


def test_deletes_and_closes_if_the_agent_can(client, phone, agent, fake):
    fake.can(close={}, delete={})
    restart(client, phone, agent)
    chat, _, _ = phone.ask()
    phone.send(type="delete", conversation_id=chat)
    wait_for(lambda: fake.methods()[-2:] == ["session/close", "session/delete"])


def test_closes_chats_that_are_not_used(client, phone, agent, fake, monkeypatch):
    monkeypatch.setattr(Options, "of", lambda settings: Options(most_open=2))
    fake.can(close={}, resume={})
    restart(client, phone, agent)
    first, _, _ = phone.ask()
    phone.ask()
    phone.ask()
    wait_for(lambda: ("session/close", {"sessionId": "s1"}) in fake.seen)
    phone.ask("Back", first)
    assert ("session/resume", "s1") in [(method, params.get("sessionId")) for method, params in fake.seen]


@pytest.mark.parametrize(
    ("ending", "reason"),
    [
        ("max_tokens", "cut off"),
        ("refusal", "refused to answer"),
        ("max_turn_requests", "too many steps"),
        ("cancelled", "before it was done"),
        ({"code": -32603, "message": "Out of credit"}, "reported a problem: Out of credit"),
        ({"code": -32000, "message": "x"}, "isn't signed in"),
    ],
)
def test_says_why_a_reply_failed(phone, fake, ending, reason):
    fake.script = [say("Hel"), ending]
    _, text, done = phone.ask()
    assert (text, done["state"]) == ("Hel", "failed") and reason in done["reason"]


def test_a_reply_without_words(phone, fake):
    fake.script = [TOOL, "end_turn"]
    assert "without saying anything" in phone.ask()[2]["reason"]


def test_an_agent_that_crashes_comes_back(client, phone, fake):
    fake.script = [say("Hel"), "crash"]
    chat, _, done = phone.ask()
    assert done["state"] in ("failed", "interrupted")
    wait_for(lambda: shown(client)["state"] == "ready" and fake.closes == 1)
    fake.script = [say("Back"), "end_turn"]
    while phone.next("status")["agent_state"] != "ready":
        pass
    assert phone.ask("Hi", chat)[1] == "Back"


@pytest.mark.parametrize(
    ("hello", "errors", "silent", "problem"),
    [
        ({"protocolVersion": 2}, {}, set(), "another version"),
        ({}, {"initialize": {"code": -32000, "message": ""}}, set(), "isn't signed in"),
        ({}, {}, {"initialize"}, "didn't answer in time"),
    ],
)
def test_says_why_it_cannot_start(client, fake, monkeypatch, hello, errors, silent, problem):
    monkeypatch.setattr("agenteller.agents.acp.START_TIME", 0.05)
    fake.hello, fake.errors, fake.silent = hello, errors, silent
    client.post("/api/agents", json={"name": "Atlas", "connection": "pretend"})
    wait_for(lambda: problem in shown(client)["problem"])


def test_chats_from_before_they_had_sessions(tmp_path):
    old = Database(tmp_path / "old.db")
    old.connection.execute("INSERT INTO agents (id, name, path, connection) VALUES ('a', 'Atlas', 'atlas', 'pretend')")
    old.connection.execute("INSERT INTO chats (id, agent_id, title, created, last_used, change) VALUES ('c', 'a', '', '', '', 1)")
    old.connection.execute("ALTER TABLE chats DROP COLUMN session")
    old.connection.commit()
    assert Database(tmp_path / "old.db").one("SELECT session FROM chats")["session"] is None


def test_it_is_switched_to_the_mode_that_asks(client, fake, agent, phone, monkeypatch):
    fake.can(load=True)
    monkeypatch.setattr(FakePipe, "asking_mode", "careful")
    client.post(f"/api/agents/{agent}/stop"), client.post(f"/api/agents/{agent}/start")
    wait_for(lambda: shown(client)["state"] == "ready")
    chat, *_ = phone.ask()
    assert fake.methods()[-3:] == ["session/new", "session/set_mode", "session/prompt"]
    assert ("session/set_mode", {"sessionId": "s1", "modeId": "careful"}) in fake.seen
    client.post(f"/api/agents/{agent}/stop"), client.post(f"/api/agents/{agent}/start")
    wait_for(lambda: shown(client)["state"] == "ready")
    phone.ask(chat=chat)
    assert fake.methods()[-3:] == ["session/load", "session/set_mode", "session/prompt"]


def test_there_is_no_chat_if_it_cannot_be_made_to_ask(fake, phone, monkeypatch):
    monkeypatch.setattr(FakePipe, "asking_mode", "careful")
    fake.errors["session/set_mode"] = {"code": -32602, "message": "No such mode"}
    phone.ask()
    assert fake.prompts() == []
