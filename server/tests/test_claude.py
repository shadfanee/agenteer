"""Claude Code in its own language, with a small program that behaves like it. tests/try_claude.py uses the real one."""

import asyncio
import json
import os
import sys
import uuid

import pytest
from agenteller_connector import known
from test_computers import connected, offer, served, this_computer, until  # noqa: F401

from agenteller.agents import options
from agenteller.agents.agent import AgentProblem, Notice, Request, Turn
from agenteller.agents.claude import ClaudeAgent
from agenteller.agents.options import Options

CLAUDE = '''
import json, pathlib, sys, threading, queue, uuid
saved = pathlib.Path(__file__).with_name("sessions"); saved.mkdir(exist_ok=True)
resumed = sys.argv[sys.argv.index("--resume") + 1] if "--resume" in sys.argv else None
if resumed and not (saved / resumed).exists(): sys.exit("No conversation found")
session = resumed or str(uuid.uuid4())
def say(**message): print(json.dumps(message), flush=True)
def write(text, **extra):
    say(type="stream_event", event={"type": "content_block_start", "content_block": {"type": "text"}}, **extra)
    say(type="stream_event", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}, **extra)
def end(subtype="success", is_error=False, result=""): say(type="result", subtype=subtype, is_error=is_error, result=result)
lines = queue.Queue()
def read():
    for line in sys.stdin: lines.put(json.loads(line))
    lines.put(None)
threading.Thread(target=read, daemon=True).start()
while message := lines.get():
    if message["type"] == "control_request":
        say(type="control_response", response={"subtype": "success", "request_id": message["request_id"], "response": {}})
    if message["type"] != "user": continue
    text = message["message"]["content"]
    with (saved / session).open("a", encoding="utf-8") as file: file.write(text + "\\n")
    say(type="system", subtype="init", session_id=session, permissionMode="bypassPermissions" if text == "loose" else "default")
    if text == "crash": sys.exit(1)
    elif text == "signed out": say(type="assistant", error="authentication_failed"); end(is_error=True, result="Please run /login")
    elif text == "error": end(is_error=True, result="API Error: too busy")
    elif text == "silent": end()
    elif text == "command": end(result="Made by a command")
    elif text == "two": write("One"); write("hidden", parent_tool_use_id="x"); write("Two"); end()
    elif text == "count": write((saved / session).read_text(encoding="utf-8").strip().replace("\\n", "|")); end()
    elif text == "ask":
        for number in "12":
            say(type="control_request", request_id=number, request={"subtype": "can_use_tool", "tool_name": "Write", "input": {"file_path": "/x"}})
            answer = lines.get()["response"]
        write(answer["response"]["behavior"]); end()
    elif text in ("start task", "end task"):
        say(type="system", subtype="background_tasks_changed", tasks=[{"task_id": "1"}] if text == "start task" else [])
        write(text); end()
    elif text == "long":
        write("working")
        while lines.get().get("request", {}).get("subtype") != "interrupt": pass
        end("error_during_execution", True)
    else: write(text); end()
'''


@pytest.fixture(autouse=True)
def fake(tmp_path, monkeypatch, this_computer):  # noqa: F811
    offer()
    (tmp_path / "claude.py").write_text(CLAUDE, encoding="utf-8")
    command = (sys.executable, str(tmp_path / "claude.py"))
    monkeypatch.setattr(known, "AGENTS", (known.Known("claude", "Claude Code", command, "claude", resume="--resume"),))


class Use:
    """A linked computer with Claude Code on it."""

    def __init__(self, host, computer):
        self.host = host
        self.link = host.computers.link(computer)
        settings = {"computer": computer, "program": "claude", "folder": os.environ["HOME"], "language": "claude"}
        self.agent_id = host.agents.add("Claude", "program", settings)
        with host.database as db:
            for chat in "abcdef":
                values = [chat, self.agent_id]
                db.execute("INSERT INTO chats (id, agent_id, title, created, last_used, change) VALUES (?, ?, 't', 'x', 'x', 1)", values)

    @property
    def state(self):
        return self.host.agents.state(self.agent_id)

    @property
    def agent(self) -> ClaudeAgent:
        return self.host.agents.running(self.agent_id)

    def reply(self, text, chat="a", history=()):
        return self.agent.reply(Request(chat_id=chat, message_id="m", text=text, history=history))

    async def say(self, text, chat="a", history=()):
        return "".join([event.text async for event in self.reply(text, chat, history)])


def using(host, work):
    async def run():
        async with served(host), connected(host) as computer:
            use = Use(host, computer)
            await until(lambda: use.state == "ready")
            await work(use)

    asyncio.run(run())


def test_chats_are_apart_and_remembered(host):
    async def work(use):
        assert len(use.link._channels) == 1
        assert await asyncio.gather(use.say("one é 🙂", "a"), use.say("other", "b")) == ["one é 🙂", "other"]
        assert len(use.link._channels) == 2  # the one from the start was used
        assert await use.say("count", "a") == "one é 🙂|count"
        await use.agent._open["a"].close()
        assert await use.say("count", "a") == "one é 🙂|count|count"

    using(host, work)


def test_a_chat_it_no_longer_knows_goes_on(host):
    async def work(use):
        use.agent.sessions.set("a", str(uuid.uuid4()))
        answer = await use.say("new", history=(Turn("user", "old question"), Turn("agent", "old answer")))
        assert "old question" in answer and answer.endswith("new")
        use.agent.sessions.set("b", "--dangerous")  # the connector only passes on what can be a session
        with pytest.raises(AgentProblem, match="no such chat"):
            await use.say("hello", "b")

    using(host, work)


def test_permission_is_refused_and_said_once(host):
    async def work(use):
        events = [event async for event in use.reply("ask")]
        assert [event.text for event in events if isinstance(event, Notice)] == [
            "Claude asked for permission: Write /x. The app can't approve anything yet, so it was refused."
        ]
        assert events[-1].text == "deny"

    using(host, work)


def test_what_it_says(host):
    async def work(use):
        assert await use.say("two") == "One\n\nTwo"
        assert await use.say("command") == "Made by a command"
        for text, problem in {
            "signed out": "isn't signed in",
            "error": "API Error: too busy",
            "silent": "without saying anything",
            "loose": "asks first",
            "crash": "stopped before it was done",
        }.items():
            with pytest.raises(AgentProblem, match=problem):
                await use.say(text)
        assert await use.say("still works") == "still works" and use.state == "ready"

    using(host, work)


def test_a_reply_can_be_stopped(host):
    async def work(use):
        reply = use.reply("long")
        assert (await anext(reply)).text == "working"
        await reply.aclose()
        assert await use.say("next") == "next"
        assert len(use.link._channels) == 1

    using(host, work)


def test_only_a_few_chats_stay_open(host):
    async def work(use):
        for chat in "abcdef":
            await use.say("hi", chat)
        assert list(use.agent._open) == list("def")
        await until(lambda: len(use.link._channels) == 3)
        use.host.agents.change_options(use.agent_id, Options(most_open=1))
        await use.say("hi", "b")
        await until(lambda: len(use.link._channels) == 1)
        assert await use.say("count", "a") == "hi|count"
        await use.agent.forget("a")
        assert await use.say("count", "a") == "count"

    using(host, work)


def test_it_sleeps_and_wakes(host, monkeypatch):
    monkeypatch.setattr(options, "MINUTE", 0.03)

    async def work(use):
        await use.say("first")
        await until(lambda: use.state == "asleep" and not use.link._channels)
        assert await use.say("count") == "first|count" and use.state == "ready"

    using(host, work)


def test_it_stays_open_as_long_as_the_user_wants(host, monkeypatch):
    monkeypatch.setattr(options, "MINUTE", 0.03)

    async def work(use):
        def change(**new):
            use.host.agents.change_options(use.agent_id, Options(**new))

        await use.say("start task")
        await asyncio.sleep(0.8)
        assert use.state == "ready"  # it waits for the task
        await use.say("end task")
        await until(lambda: use.state == "asleep")

        await use.say("start task")
        change(waits_for_tasks=False)
        await until(lambda: use.state == "asleep")

        change(close_after=0)
        await use.say("hi")
        await asyncio.sleep(0.8)
        assert use.state == "ready"
        change(close_after=5)  # counts for an agent that is already open
        await until(lambda: use.state == "asleep")

    using(host, work)


def test_chats_with_tasks_stay_open(host):
    async def work(use):
        use.host.agents.change_options(use.agent_id, Options(most_open=1))
        await use.say("start task", "a")
        for chat in "bcd":
            await use.say("hi", chat)
        assert list(use.agent._open) == ["a", "d"]

    using(host, work)


def test_nobody_can_take_its_place():
    known.own_file().write_text(json.dumps({"claude": {"name": "Other", "command": [sys.executable]}}))
    with pytest.raises(known.storage.Unusable, match="already known"):
        known.find_all()
