"""An agent behind a web address, with a small server that plays the model's part."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from test_agents import finish, log_texts, shown, wait_for
from test_devices import Phone, new_invite

from agenteller.agents import registry
from agenteller.agents.agent import Request, Turn
from agenteller.agents.web_address import clean_url, to_messages

KEY = "sk-very-secret"


def piece(text, **more):
    return "data: " + json.dumps({"choices": [{"delta": {"content": text}, **more}]}) + "\n\n"


class Model(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.seen.append((self.path, self.headers.get("Authorization")))
        self.answer(self.server.check_status, self.server.models)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, self.headers.get("Authorization")))
        self.server.asked.append(body)
        if not body:
            return self.answer(self.server.probe_status, "{}")
        self.answer(self.server.status, self.server.body)

    def answer(self, status, body):
        self.send_response(status)
        if status == 302:
            self.send_header("Location", "/elsewhere")
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setattr(registry, "PAUSES", (0.01,))
    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    server.probe_status = 404
    server.models = '{"data": [{"id": "small"}, {"id": "Large"}, {"id": "small"}]}'
    server.check_status, server.status, server.seen, server.asked = 200, 200, [], []
    server.body = ": ping\n\n" + piece("Hel") + piece("lo ✓\u2028!") + piece(None, finish_reason="stop") + "data: [DONE]\n\n"
    server.url = f"http://127.0.0.1:{server.server_port}/v1"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def add(client, url, model="small", key=KEY):
    settings = {"url": url, "model": model, "key": key}
    return client.post("/api/agents", json={"name": "Atlas", "connection": "address", "settings": settings})


@pytest.fixture
def agent(client, model):
    agent = add(client, model.url).json()["id"]
    wait_for(lambda: shown(client)["state"] == "ready")
    return agent


@pytest.fixture
def phone(client, host, agent):
    with Phone(client, host, agent, invite=new_invite(client, agent)["invite"]) as phone:
        phone.next("hello"), phone.next("chats"), phone.next("status")
        yield phone


def test_the_model_answers_with_the_whole_chat(client, phone, model):
    chat, _ = phone.say("Hi")
    assert finish(phone)["state"] == "done"
    phone.say("More", chat)
    finish(phone)
    first, second = model.asked
    assert first == {"model": "small", "messages": [{"role": "user", "content": "Hi"}], "stream": True}
    assert [m["content"] for m in second["messages"]] == ["Hi", "Hello ✓\u2028!", "More"]
    assert set(model.seen) == {("/v1/models", f"Bearer {KEY}"), ("/v1/chat/completions", f"Bearer {KEY}")}


@pytest.mark.parametrize(
    ("status", "body", "reason"),
    [
        (404, '{"error": {"message": "No model small"}}', "answered with error 404: No model small"),
        (400, json.dumps({"error": f"bad {KEY}"}), "answered with error 400: bad …"),
        (400, '[{"error": {"message": "No such model"}}]', "answered with error 400: No such model"),
        (400, '{"detail": "Too long"}', "answered with error 400: Too long"),
        (500, "<html>secret page</html>", "answered with error 500."),
        (401, "", "refused the API key."),
        (302, "", "points to another address."),
        (200, 'data: {"error": {"message": "Out of memory"}}\n\n', "reported an error: Out of memory"),
        (200, piece("Hel"), "broke before the reply was done."),
        (200, "data: [DONE]\n\n", "sent an empty reply."),
        (200, "data: nonsense\n\n", "something Agenteller doesn't understand."),
    ],
)
def test_says_why_a_reply_failed(phone, model, status, body, reason):
    model.status, model.body = status, body
    phone.say("Hi")
    done = finish(phone)
    assert done["state"] == "failed" and reason in done["reason"] and KEY not in done["reason"]


@pytest.mark.parametrize(
    ("status", "key", "problem"),
    [(401, KEY, "refused the API key"), (401, "", "needs an API key"), (404, "", "usually ends with /v1"), (302, KEY, "another address")],
)
def test_says_why_it_cannot_connect(client, model, status, key, problem):
    model.check_status = status
    add(client, model.url, key=key)
    wait_for(lambda: problem in shown(client)["problem"])
    assert not any("elsewhere" in path for path, _ in model.seen)  # redirects aren't followed


@pytest.mark.parametrize("status", [403, 404, 405])
def test_a_server_that_only_chats(client, model, status):
    model.check_status, model.probe_status = status, 400
    add(client, model.url)
    wait_for(lambda: shown(client)["state"] == "ready")


def test_a_key_that_may_not_even_chat(client, model):
    model.check_status = model.probe_status = 403
    add(client, model.url)
    wait_for(lambda: "refused the API key" in shown(client)["problem"])


def test_explains_localhost_in_docker(client, monkeypatch):
    monkeypatch.setattr("agenteller.agents.web_address.IN_DOCKER", True)
    add(client, "http://localhost:1")
    wait_for(lambda: "called host.docker.internal" in shown(client)["problem"])


def test_a_server_that_goes_away(client, phone, model):
    model.shutdown()
    model.server_close()
    phone.say("Hi")
    done = finish(phone)
    assert done["state"] == "failed" and "Nothing answers at 127.0.0.1" in done["reason"]
    assert phone.next("status")["agent_state"] == "offline"


def test_the_key_is_never_shown(client, agent, model):
    assert shown(client)["settings"] == {"url": model.url, "model": "small", "hasKey": True}
    assert KEY not in client.get("/api/state").text + client.get("/api/logs").text


def test_changing_the_connection(client, agent, model):
    change = lambda **new: client.put(f"/api/agents/{agent}/connection", json={"url": model.url, "model": "small"} | new)  # noqa: E731
    assert change(model="large").status_code == 204
    wait_for(lambda: shown(client)["state"] == "ready")
    assert shown(client)["settings"] == {"url": model.url, "model": "large", "hasKey": True}
    assert "Connection changed" in log_texts(client)
    refused = change(url="http://thief.example/v1")
    assert refused.status_code == 422 and "API key again" in refused.json()["detail"]
    assert change(key="").status_code == 204
    assert shown(client)["settings"]["hasKey"] is False


def find(client, url, **more):
    return client.post("/api/models", json={"url": url, **more})


def test_lists_the_models(client, model):
    assert find(client, model.url.removesuffix("/v1"), key=KEY).json() == ["Large", "small"]
    assert model.seen == [("/v1/models", f"Bearer {KEY}")]


def test_lists_models_with_the_saved_key_only_at_its_server(client, agent, model):
    model.seen.clear()
    assert find(client, model.url, agent_id=agent).json() == ["Large", "small"]
    assert model.seen == [("/v1/models", f"Bearer {KEY}")]
    refused = find(client, model.url.replace("127.0.0.1", "localhost"), agent_id=agent)
    assert refused.status_code == 422 and "API key again" in refused.json()["detail"]
    assert find(client, model.url, agent_id=agent, key="").status_code == 200
    assert model.seen[1:] == [("/v1/models", None)]


@pytest.mark.parametrize(
    ("status", "models", "reason"),
    [
        (401, "", "needs an API key"),
        (404, "", "no list of models"),
        (200, "<html>", "didn't send a list"),
        (200, "[]", "didn't send a list"),
        (200, '{"data": [1]}', "didn't send a list"),
    ],
)
def test_says_why_there_is_no_list(client, model, status, models, reason):
    model.check_status, model.models = status, models
    answer = find(client, model.url)
    assert answer.status_code == 422 and reason in answer.json()["detail"]
    assert find(client, "nonsense").status_code == 422


def test_only_the_admin_can_list_models(client, model):
    client.cookies.clear()
    assert find(client, model.url).status_code == 401 and not model.seen


def test_changing_an_agent_that_is_off_keeps_it_off(client, agent, model):
    client.post(f"/api/agents/{agent}/stop")
    client.put(f"/api/agents/{agent}/connection", json={"url": model.url, "model": "large"})
    assert (shown(client)["isOn"], shown(client)["settings"]["model"]) == (False, "large")


def test_a_pretend_agent_has_no_connection_to_change(client):
    agent = client.post("/api/agents", json={"name": "Atlas", "connection": "pretend"}).json()["id"]
    assert client.put(f"/api/agents/{agent}/connection", json={"url": "http://a/v1", "model": "b"}).status_code == 409


@pytest.mark.parametrize(
    "bad",
    [{"url": "ftp://a"}, {"url": "a:80"}, {"url": "http://"}, {"url": "http://me:pw@a"}, {"url": "http://a/?b"}, {"url": "http://a:x"},
     {"model": " "}, {"key": "a\nb"}, {"key": "ключ"}],
)  # fmt: skip
def test_refuses_bad_settings(client, bad):
    answer = client.post(
        "/api/agents", json={"name": "Atlas", "connection": "address", "settings": {"url": "http://a/v1", "model": "b"} | bad}
    )
    assert answer.status_code == 422 and isinstance(answer.json()["detail"], str)
    assert client.get("/api/state").json()["agents"] == []


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("http://localhost:11434", "http://localhost:11434/v1"),
        ("https://a.example/api/v1/", "https://a.example/api/v1"),
        ("https://a.example/v1/chat/completions", "https://a.example/v1"),
    ],
)
def test_addresses_are_tidied(typed, kept):
    assert clean_url(typed) == kept


def test_messages_take_turns():
    history = (Turn("agent", "cut off"), Turn("user", "One"), Turn("user", "Two"), Turn("agent", "Three"))
    assert to_messages(Request("chat", "message", "Four", history)) == [
        {"role": "user", "content": "One\n\nTwo"},
        {"role": "assistant", "content": "Three"},
        {"role": "user", "content": "Four"},
    ]
