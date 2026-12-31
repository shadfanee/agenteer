"""The protocol, from a device's side."""

import contextlib
import time
import uuid

import pytest
from device import Key, PasswordProof, read_token
from starlette.websockets import WebSocketDisconnect

from agenteller.access import devices, invites, password
from agenteller.chats.store import ChatStore
from agenteller.database import Database
from agenteller.encoding import from_base64url


@pytest.fixture
def agent(client):
    return client.post("/api/agents", json={"name": "Atlas", "connection": "pretend"}).json()["id"]


def path(host, agent_id):
    return "ws://localhost:9000/" + host.agents.find(agent_id)["path"]


def new_invite(client, agent_id):
    return read_token(client.post(f"/api/agents/{agent_id}/invites").json()["token"])


class Phone:
    """Logs in and says hello. `extra` is the invite or password."""

    def __init__(self, client, host, agent_id, key=None, hello=None, **extra):
        self.key = key or Key()
        self._socket = client.websocket_connect(path(host, agent_id))
        self._host, self._extra, self._hello = host, extra, hello or {}

    def __enter__(self):
        self.socket = self._socket.__enter__()
        challenge, fingerprint = self.next("challenge"), self._host.certificate.fingerprint
        if "password" in self._extra:
            self._extra["password"] = PasswordProof(self._extra["password"], challenge, fingerprint).message
        self.send(**self.key.login(challenge["nonce"], fingerprint, **self._extra))
        self.send(type="hello", version=1, device="iPhone", **self._hello)
        return self

    def __exit__(self, *error):
        self._socket.__exit__(*error)

    def send(self, **message):
        self.socket.send_json(message)

    def next(self, kind):
        """The next message, which has to be of this kind."""
        message = self.socket.receive_json()
        assert message["type"] == kind, message
        return message

    def until(self, kind):
        while (message := self.socket.receive_json())["type"] != kind:
            pass
        return message

    def say(self, text, chat=None, message=None):
        chat, message = chat or str(uuid.uuid4()), message or str(uuid.uuid4())
        self.send(type="user_message", conversation_id=chat, message_id=message, text=text)
        return chat, message


@pytest.fixture
def phone(client, host, agent):
    with Phone(client, host, agent, invite=new_invite(client, agent)["invite"]) as phone:
        phone.hello, phone.chats, phone.status = phone.next("hello"), phone.next("chats"), phone.next("status")
        yield phone


def test_the_token_has_the_profile(client, host, agent):
    token = new_invite(client, agent)
    assert token["id"] == agent
    assert token["metadata"] == {"name": "Atlas", "address": "home.example.net:8443/atlas"}


def test_connects_with_an_invite(client, phone, agent):
    token = new_invite(client, agent)
    assert phone.hello["agent"] == {"id": token["id"], "metadata": token["metadata"]}  # the same shape as the QR code
    assert phone.chats["complete"] is True and phone.chats["changed"] == []


def test_a_known_device_needs_no_invite(client, host, agent):
    key, invite = Key(), new_invite(client, agent)["invite"]
    for extra in ({"invite": invite}, {}, {"invite": invite}):  # the last one tries again, as after a lost connection
        with Phone(client, host, agent, key, **extra) as phone:
            phone.next("hello")
    assert len(client.get("/api/state").json()["devices"]) == 1


def refused(client, host, agent_id, key=None, **extra):
    with Phone(client, host, agent_id, key, **extra) as phone:
        assert phone.next("error")["code"] == "login_failed"
        with pytest.raises(WebSocketDisconnect):
            phone.socket.receive_json()
    return True


def test_an_invite_works_once_and_for_one_agent(client, host, agent):
    other = client.post("/api/agents", json={"name": "Other", "connection": "pretend"}).json()["id"]
    invite = new_invite(client, agent)["invite"]
    assert refused(client, host, other, invite=invite)
    key = Key()
    with Phone(client, host, agent, key, invite=invite) as phone:
        phone.next("hello")
    assert refused(client, host, agent, invite=invite)
    assert refused(client, host, other, key)  # a device only reaches the agent it was added to
    assert refused(client, host, agent)


def test_an_invite_expires(client, host, agent, monkeypatch):
    invite = new_invite(client, agent)["invite"]
    later = time.time() + invites.LIFETIME + 1
    monkeypatch.setattr(invites.time, "time", lambda: later)
    assert refused(client, host, agent, invite=invite)


def preview(client, host, agent_id, seen=None, **extra):
    """The answer to a preview, after which the connection has to close. `seen` is the fingerprint the app saw."""
    with client.websocket_connect(path(host, agent_id)) as socket:
        challenge = socket.receive_json()
        if "password" in extra:
            proof = PasswordProof(extra["password"], challenge, seen or host.certificate.fingerprint)
            extra["password"] = proof.message
        socket.send_json({"type": "preview", **extra})
        answer = socket.receive_json()
        if "password" in extra and answer["type"] == "preview":
            assert answer.pop("proof") == proof.expected
        with pytest.raises(WebSocketDisconnect):
            socket.receive_json()
    return answer


def test_a_preview_adds_no_device_and_keeps_the_invite(client, host, agent):
    token = new_invite(client, agent)
    profile = {"id": agent, "metadata": token["metadata"]}
    assert preview(client, host, agent, invite=token["invite"]) == {"type": "preview", "agent": profile}
    photo = b"\xff\xd8\xff" + b"picture" * 100
    client.put(f"/api/agents/{agent}/photo", content=photo)
    answer = preview(client, host, agent, invite=token["invite"])
    assert from_base64url(answer["photo"]) == photo and answer["agent"]["metadata"]["photo_id"]
    assert client.get("/api/state").json()["devices"] == []
    with Phone(client, host, agent, invite=token["invite"]) as phone:
        phone.next("hello")
    assert preview(client, host, agent, invite=token["invite"])["code"] == "login_failed"


def test_a_preview_needs_a_good_invite_for_this_agent(client, host, agent, monkeypatch):
    other = client.post("/api/agents", json={"name": "Other", "connection": "pretend"}).json()["id"]
    invite = new_invite(client, agent)["invite"]
    assert preview(client, host, other, invite=invite)["code"] == "login_failed"
    assert preview(client, host, agent)["code"] == "login_failed"
    later = time.time() + invites.LIFETIME + 1
    monkeypatch.setattr(invites.time, "time", lambda: later)
    assert preview(client, host, agent, invite=invite)["code"] == "login_failed"


def test_guessing_passwords_with_previews_is_limited(client, host, agent, monkeypatch):
    monkeypatch.setattr(password, "WRONG_PER_DAY", 2)
    good = "correct horse battery"
    client.put(f"/api/agents/{agent}/password", json={"password": good})
    assert preview(client, host, agent, password=good)["agent"]["id"] == agent
    for _ in range(2):
        assert preview(client, host, agent, password="wrong horse battery")["code"] == "login_failed"
    assert preview(client, host, agent, password=good)["code"] == "login_failed"  # turned off


def test_a_password_proof_only_works_for_the_server_and_connection_it_was_made_for(client, host, agent):
    good = "correct horse bättery"
    client.put(f"/api/agents/{agent}/password", json={"password": good})
    assert preview(client, host, agent, password=good)["type"] == "preview"
    assert preview(client, host, agent, seen=b"x" * 32, password=good)["code"] == "login_failed"  # passed on by an impostor
    with client.websocket_connect(path(host, agent)) as socket:
        proof = PasswordProof(good, socket.receive_json(), host.certificate.fingerprint).message
    with client.websocket_connect(path(host, agent)) as socket:  # recorded and tried again
        socket.receive_json()
        socket.send_json({"type": "preview", "password": proof})
        assert socket.receive_json()["code"] == "login_failed"


def test_what_is_kept_is_not_enough_to_make_a_proof(client, host, agent):
    client.put(f"/api/agents/{agent}/password", json={"password": "correct horse battery"})
    kept = host.agents.find(agent)["password_hash"]
    assert "horse" not in kept
    for part in kept.split("."):
        assert preview(client, host, agent, password=part)["code"] == "login_failed"


def test_strangers_cannot_tell_which_agents_exist(client, host, agent):
    def salt(at):
        with client.websocket_connect(f"ws://localhost:9000/{at}") as socket:
            return socket.receive_json()["salt"]

    client.put(f"/api/agents/{agent}/password", json={"password": "correct horse battery"})
    assert salt("atlas") == salt("atlas") and salt("nobody") == salt("nobody") != salt("atlas")
    assert len(salt("nobody")) == len(salt("atlas"))


@pytest.mark.parametrize("bad", ["text", {}, {"nonce": "AA", "proof": "AA"}, {"nonce": "A" * 43, "proof": "A" * 40}])
def test_refuses_broken_password_proofs(client, host, agent, bad):
    client.put(f"/api/agents/{agent}/password", json={"password": "correct horse battery"})
    with client.websocket_connect(path(host, agent)) as socket:
        socket.receive_json()
        socket.send_json({"type": "preview", "password": bad})
        assert socket.receive_json()["code"] == "login_failed"


def test_refuses_a_signature_for_another_server(client, host, agent):
    key, invite = Key(), new_invite(client, agent)["invite"]
    with client.websocket_connect("ws://localhost:9000/atlas") as socket:
        socket.send_json(key.login(socket.receive_json()["nonce"], b"x" * 32, invite=invite))
        assert socket.receive_json()["code"] == "login_failed"


def test_connects_with_the_password(client, host, agent):
    good = "correct horse battery"
    assert client.put(f"/api/agents/{agent}/password", json={"password": "short"}).status_code == 422
    assert client.put(f"/api/agents/{agent}/password", json={"password": good}).status_code == 204
    assert refused(client, host, agent, password="wrong horse battery")
    with Phone(client, host, agent, password=good) as phone:
        phone.next("hello")
    client.delete(f"/api/agents/{agent}/password")
    assert refused(client, host, agent, password=good)


def test_too_many_wrong_passwords_turn_it_off(client, host, agent, monkeypatch):
    monkeypatch.setattr(password, "WRONG_PER_DAY", 2)
    client.put(f"/api/agents/{agent}/password", json={"password": "correct horse battery"})
    for _ in range(2):
        refused(client, host, agent, password="wrong horse battery")
    assert client.get("/api/state").json()["agents"][0]["hasPassword"] is False


def test_an_address_is_refused_after_too_many_failed_logins(client, host, agent):
    good, known = "correct horse battery", Key()
    client.put(f"/api/agents/{agent}/password", json={"password": good})
    with Phone(client, host, agent, known, invite=new_invite(client, agent)["invite"]) as phone:
        phone.next("hello")
    for _ in range(10):
        refused(client, host, agent)
    invite = new_invite(client, agent)["invite"]
    assert refused(client, host, agent, invite=invite)
    assert preview(client, host, agent, invite=invite)["code"] == "login_failed"
    assert preview(client, host, agent, password=good)["code"] == "login_failed"
    with Phone(client, host, agent, known) as phone:  # a known device isn't affected by a stranger at its address
        phone.next("hello")


def test_guesses_on_connections_opened_before_the_limit_count_too(client, host, agent):
    client.put(f"/api/agents/{agent}/password", json={"password": "correct horse battery"})
    with contextlib.ExitStack() as stack:
        sockets = [stack.enter_context(client.websocket_connect(path(host, agent))) for _ in range(60)]
        for socket in sockets:
            challenge = socket.receive_json()
            proof = {"nonce": challenge["nonce"], "proof": challenge["nonce"]}
            socket.send_json({"type": "preview", "password": proof})
            assert socket.receive_json()["code"] == "login_failed"
    assert host.agents.find(agent)["wrong_passwords"] == 10
    assert client.get("/api/state").json()["agents"][0]["hasPassword"]


def test_passwords_can_be_turned_off_for_all_agents(client, host, agent):
    good = "correct horse battery"
    client.put(f"/api/agents/{agent}/password", json={"password": good})
    assert client.get("/api/state").json()["server"]["allowsPasswords"]
    assert client.put("/api/server/passwords", json={"allowed": False}).status_code == 204
    assert not client.get("/api/state").json()["server"]["allowsPasswords"]
    assert preview(client, host, agent, password=good)["code"] == "login_failed"
    assert refused(client, host, agent, password=good)
    assert preview(client, host, agent, invite=new_invite(client, agent)["invite"])["type"] == "preview"
    client.put("/api/server/passwords", json={"allowed": True})
    assert preview(client, host, agent, password=good)["type"] == "preview"


def test_a_message_gets_a_streamed_reply(client, phone):
    chat, message = phone.say("Hello there\nsecond line")
    mine, reply = phone.next("message"), phone.next("message")
    assert mine["message"]["message_id"] == message and mine["message"]["state"] == "done"
    assert reply["message"]["reply_to"] == message and reply["message"]["state"] == "writing"
    listed = phone.next("chats")["changed"][0]
    assert listed["title"] == "Hello there" and listed["change"] == reply["change"]
    doing = client.get("/api/state").json()["agents"][0]["reply"]
    assert doing["chat"] == "Hello there" and doing["device"] == "iPhone"
    text = ""
    while (piece := phone.socket.receive_json())["type"] == "token":
        text += piece["text"]
    assert piece["type"] == "message_done" and piece["state"] == "done" and "reason" not in piece
    assert "Hello there" in text
    assert phone.next("chats")["changed"][0]["change"] == piece["change"]
    phone.send(type="history_request", conversation_id=chat.upper())
    history = phone.next("history")
    assert [m["text"] for m in history["messages"]] == ["Hello there\nsecond line", text]
    assert history["change"] == piece["change"] and history["has_more"] is False


def test_sending_twice_gives_one_reply(phone):
    chat, message = phone.say("Hi")
    phone.until("message_done")
    phone.next("chats")
    phone.say("Hi", chat, message)
    again = phone.next("message")
    assert again["message"]["message_id"] == message and "change" not in again
    phone.send(type="history_request", conversation_id=chat)
    assert len(phone.next("history")["messages"]) == 2


def test_one_reply_at_a_time_and_cancel(phone, monkeypatch):
    monkeypatch.setattr("agenteller.agents.pretend.PretendAgent.PER_WORD", 5)
    chat, _ = phone.say("Hi")
    phone.next("message")
    reply = phone.next("message")["message"]["message_id"]
    phone.say("Hello?", chat)
    assert phone.until("error")["code"] == "busy"
    phone.send(type="cancel", conversation_id=chat, message_id=reply)
    assert phone.next("message_done")["state"] == "stopped"
    phone.next("chats")
    phone.say("Again", chat)
    assert phone.next("message")["message"]["text"] == "Again"


def test_retry_replaces_the_last_reply(phone):
    chat, _ = phone.say("Hi")
    first = phone.until("message_done")["message_id"]
    phone.next("chats")
    phone.say("More", chat)
    reply = phone.until("message_done")["message_id"]
    phone.next("chats")

    phone.send(type="retry", conversation_id=chat, message_id=first)
    assert phone.next("error")["code"] == "bad_request"

    phone.send(type="retry", conversation_id=chat, message_id=reply)
    emptied = phone.next("message")["message"]
    assert (emptied["message_id"], emptied["text"], emptied["state"]) == (reply, "", "writing")
    phone.send(type="retry", conversation_id=chat, message_id=reply)
    assert phone.until("error")["code"] == "busy"
    assert phone.until("message_done")["message_id"] == reply

    phone.send(type="history_request", conversation_id=chat)
    messages = phone.until("history")["messages"]
    assert [message["sender"] for message in messages] == ["user", "agent", "user", "agent"]
    assert messages[-1]["state"] == "done" and "More" in messages[-1]["text"]


def test_history_in_parts(phone):
    chat = None
    for number in range(3):
        chat, _ = phone.say(f"Message {number}", chat)
        phone.until("message_done")
        phone.next("chats")
    phone.send(type="history_request", conversation_id=chat, limit=2)
    newest = phone.next("history")
    assert newest["has_more"] and newest["messages"][0]["text"] == "Message 2"
    phone.send(type="history_request", conversation_id=chat, before=newest["messages"][0]["message_id"])
    older = phone.next("history")
    assert not older["has_more"] and len(older["messages"]) == 4


def test_rename_and_delete(phone):
    chat, _ = phone.say("Hi")
    phone.until("message_done")
    phone.next("chats")
    phone.send(type="rename", conversation_id=chat, title="Dinner")
    assert phone.next("chats")["changed"][0]["title"] == "Dinner"
    for _ in range(2):  # deleting twice isn't an error
        phone.send(type="delete", conversation_id=chat)
        answer = phone.next("chats")
        assert answer["deleted"] == [chat] and answer["changed"] == []
    phone.say("Come back", chat)
    assert phone.next("error")["code"] == "chat_deleted"


def test_pin(phone):
    chat, _ = phone.say("Hi")
    phone.until("message_done")
    assert phone.next("chats")["changed"][0]["is_pinned"] is False
    for is_pinned in (True, False):
        phone.send(type="pin", conversation_id=chat, is_pinned=is_pinned)
        assert phone.next("chats")["changed"][0]["is_pinned"] is is_pinned


def test_chats_from_before_pinning(tmp_path):
    old = Database(tmp_path / "old.db")
    old.connection.execute("INSERT INTO agents (id, name, path, connection) VALUES ('a', 'Atlas', 'atlas', 'pretend')")
    old.connection.execute("ALTER TABLE chats DROP COLUMN is_pinned")
    old.connection.execute(
        "INSERT INTO chats (id, agent_id, title, created, last_used, change) VALUES ('c', 'a', 'Old', '', '', 1)"
    )
    old.connection.commit()
    old.connection.close()
    assert ChatStore(Database(tmp_path / "old.db")).changes("a", None)["changed"][0]["is_pinned"] is False


def test_catches_up_after_being_away(client, host, agent):
    key = Key()
    with Phone(client, host, agent, key, invite=new_invite(client, agent)["invite"]) as phone:
        store, _ = phone.next("hello")["store_id"], phone.next("chats")
        phone.next("status")
        first, _ = phone.say("First")
        phone.until("message_done")
        change = phone.next("chats")["change"]
        second, _ = phone.say("Second")
        phone.until("message_done")
        phone.next("chats")
    with Phone(client, host, agent, key, hello={"store_id": store, "last_change": change}) as phone:
        phone.next("hello")
        missed = phone.next("chats")
        assert not missed["complete"] and [chat["conversation_id"] for chat in missed["changed"]] == [second]
    with Phone(client, host, agent, key, hello={"store_id": str(uuid.uuid4()), "last_change": change}) as phone:
        phone.next("hello")
        everything = phone.next("chats")
        assert everything["complete"] and {c["conversation_id"] for c in everything["changed"]} == {first, second}


def test_stopping_the_agent_interrupts_its_reply(client, phone, agent, monkeypatch):
    monkeypatch.setattr("agenteller.agents.pretend.PretendAgent.PER_WORD", 5)
    phone.say("Hi")
    phone.next("message"), phone.next("message"), phone.next("chats")
    client.post(f"/api/agents/{agent}/stop")
    assert phone.next("message_done")["state"] == "interrupted"
    phone.next("chats")
    assert phone.next("status")["agent_state"] == "offline"
    phone.say("Hi")
    assert phone.next("error")["code"] == "agent_unavailable"


def test_the_profile_follows_the_server(client, phone, agent):
    client.patch(f"/api/agents/{agent}", json={"name": "Hermes"})
    changed = phone.next("agent")["agent"]["metadata"]
    assert changed["name"] == "Hermes" and changed["address"].endswith("/atlas")
    photo = b"\xff\xd8\xff" + b"picture" * 100
    assert client.put(f"/api/agents/{agent}/photo", content=b"not a jpeg").status_code == 422
    assert client.put(f"/api/agents/{agent}/photo", content=photo + b"x" * 300_000).status_code == 413
    assert client.put(f"/api/agents/{agent}/photo", content=photo).status_code == 204
    photo_id = phone.next("agent")["agent"]["metadata"]["photo_id"]
    phone.send(type="photo_request", photo_id=photo_id)
    assert from_base64url(phone.next("photo")["data"]) == photo
    client.delete(f"/api/agents/{agent}/photo")
    assert "photo_id" not in phone.next("agent")["agent"]["metadata"]
    phone.send(type="photo_request", photo_id=photo_id)
    assert phone.next("error")["code"] == "not_found"


def test_removing_a_device_disconnects_it(client, host, phone, agent):
    device = client.get("/api/state").json()["devices"][0]
    assert device["isOnline"] and device["name"] == "iPhone"
    client.delete(f"/api/devices/{device['id']}")
    with pytest.raises(WebSocketDisconnect):
        phone.socket.receive_json()
    assert refused(client, host, agent, phone.key)


def test_removing_an_agent_disconnects_its_devices(client, phone, agent):
    client.delete(f"/api/agents/{agent}")
    with pytest.raises(WebSocketDisconnect):
        while True:
            phone.socket.receive_json()
    state = client.get("/api/state").json()
    assert state["agents"] == [] and state["devices"] == []


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ({"type": "teleport"}, "unsupported"),
        ({"type": "user_message", "text": "Hi"}, "bad_request"),
        ({"type": "history_request", "conversation_id": "not an id"}, "bad_request"),
        ({"type": "history_request", "conversation_id": str(uuid.uuid4())}, "not_found"),
        ({"no": "type"}, "bad_request"),
    ],
)
def test_answers_requests_it_cannot_do(phone, message, code):
    phone.send(**message)
    assert phone.next("error")["code"] == code
    phone.say("Still connected")
    phone.next("message")


def test_replies_are_interrupted_by_a_restart(host, tmp_path):
    store = ChatStore(host.database)
    agent_id = "a"
    with host.database as db:
        db.execute("INSERT INTO agents (id, name, path, connection) VALUES ('a', 'A', 'a', 'pretend')")
    store.add_exchange(agent_id, "chat", "mine", "reply", "Hi")
    store.append("reply", "Half an ans")
    store.interrupt_all()
    row = store.message("reply")
    assert row["state"] == "interrupted" and row["text"] == "Half an ans"


def test_the_console_shows_where_a_device_connected_from(client, phone):
    device = client.get("/api/state").json()["devices"][0]
    assert (device["name"], device["ip"], device["isOnline"]) == ("iPhone", "testclient", True)


def test_devices_from_before_they_had_an_ip_are_kept(tmp_path):
    file = tmp_path / "old.db"
    database = Database(file)
    database.connection.execute("ALTER TABLE devices DROP COLUMN ip")
    with database as db:
        db.execute("INSERT INTO agents (id, name, path, connection) VALUES ('a', 'Atlas', 'atlas', 'pretend')")
        db.execute("INSERT INTO devices VALUES ('d', 'a', x'01', 'iPhone', 'then', 'then')")
    database.connection.close()
    database = Database(file)
    devices.connected(database, "d", "Sam's iPhone", "10.0.0.38")
    device = database.one("SELECT * FROM devices")
    assert (device["name"], device["ip"], device["added"]) == ("Sam's iPhone", "10.0.0.38", "then")
