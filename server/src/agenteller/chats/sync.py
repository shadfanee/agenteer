"""Runs the chats: passes messages to the agents, and everything that happens to the connected devices."""

import asyncio
import logging
import time
import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Protocol

from agenteller.agents.agent import Agent, AgentLost, AgentProblem, Notice, Request
from agenteller.agents.registry import Agents
from agenteller.chats.store import ChatStore, to_message
from agenteller.messages import Cancel, Delete, HistoryRequest, Pin, Refused, Rename, Retry, UserMessage

LONGEST_REPLY = 200_000  # characters
log = logging.getLogger(__name__)


class Device(Protocol):
    id: str
    name: str

    def send(self, message: dict) -> None: ...
    def close(self) -> None: ...


class Devices:
    """The devices connected right now, by the agent they're connected to."""

    def __init__(self) -> None:
        self._devices: dict[str, set[Device]] = defaultdict(set)

    def add(self, agent_id: str, device: Device) -> None:
        self._devices[agent_id].add(device)

    def discard(self, agent_id: str, device: Device) -> None:
        self._devices[agent_id].discard(device)

    def send(self, agent_id: str, message: dict) -> None:
        for device in list(self._devices[agent_id]):
            device.send(message)

    def is_connected(self, agent_id: str, device_id: str) -> bool:
        return any(device.id == device_id for device in self._devices[agent_id])

    def close(self, agent_id: str, device_id: str | None = None) -> None:
        """Disconnects one device, or all of an agent's."""
        for device in list(self._devices[agent_id]):
            if device_id in (None, device.id):
                device.close()


@dataclass(eq=False)
class Reply:
    """A reply that is being written."""

    id: str
    agent_id: str
    chat_id: str
    chat_title: str
    device_name: str
    task: asyncio.Task = field(init=False)
    started: float = field(default_factory=time.time)


class Chats:
    def __init__(self, store: ChatStore, agents: Agents, devices: Devices) -> None:
        self._store = store
        self._agents = agents
        self._devices = devices
        self._replies: dict[str, Reply] = {}  # by chat: each has one at a time
        self._forgetting: set[asyncio.Task] = set()  # kept here, or Python could drop them halfway

    def replies(self, agent_id: str) -> list[Reply]:
        return [reply for reply in self._replies.values() if reply.agent_id == agent_id]

    # Requests from a device

    def receive(self, agent_id: str, device: Device, message: UserMessage) -> None:
        ids = {"conversation_id": message.conversation_id, "message_id": message.message_id}
        chat = self._store.find(message.conversation_id)
        if chat and chat["agent_id"] != agent_id:
            raise Refused("not_found", "There is no such chat.", **ids)
        if chat and chat["is_deleted"]:
            raise Refused("chat_deleted", "This chat was deleted.", **ids)
        if saved := self._store.message(message.message_id):
            # Sent again because the app couldn't tell whether it had arrived.
            if saved["chat_id"] != message.conversation_id or saved["sender"] != "user":
                raise Refused("bad_request", "That message ID is already used.", **ids)
            # Without a change number: the device may have missed the reply too, so it has to load the chat.
            device.send({"type": "message", "conversation_id": chat["id"], "message": to_message(saved)})
            return
        if not message.text.strip():
            raise Refused("bad_request", "The message is empty.", **ids)
        agent = self._free_agent(agent_id, ids)

        reply_id = str(uuid.uuid4())
        changes = self._store.add_exchange(agent_id, message.conversation_id, message.message_id, reply_id, message.text)
        for message_id, change in zip((message.message_id, reply_id), changes, strict=True):
            self._send_message(agent_id, message_id, change)
        self._send_changes(agent_id, changes[0] - 1)
        self._start(agent, agent_id, message.conversation_id, reply_id, message.message_id, device)

    def retry(self, agent_id: str, device: Device, request: Retry) -> None:
        """Has the last reply written again, in place of the old one."""
        ids = {"conversation_id": request.conversation_id, "message_id": request.message_id}
        chat = self._chat(agent_id, request.conversation_id)
        agent = self._free_agent(agent_id, ids)
        last = self._store.last_message(chat["id"])
        if not last or last["id"] != request.message_id or last["sender"] != "agent" or not last["reply_to"]:
            raise Refused("bad_request", "Only the last reply can be written again.", **ids)
        change = self._store.restart(chat["id"], last["id"])
        self._send_message(agent_id, last["id"], change)
        self._send_changes(agent_id, change - 1)
        self._start(agent, agent_id, chat["id"], last["id"], last["reply_to"], device, is_retry=True)

    def history(self, agent_id: str, request: HistoryRequest) -> dict:
        answer = self._store.history(self._chat(agent_id, request.conversation_id), request.before, request.limit)
        if not answer:
            raise Refused("not_found", "There is no such message.", conversation_id=request.conversation_id)
        return answer

    def rename(self, agent_id: str, request: Rename) -> None:
        chat = self._chat(agent_id, request.conversation_id)
        self._store.rename(chat["id"], request.title)
        self._send_changes(agent_id, chat["change"])

    def pin(self, agent_id: str, request: Pin) -> None:
        chat = self._chat(agent_id, request.conversation_id)
        self._store.pin(chat["id"], request.is_pinned)
        self._send_changes(agent_id, chat["change"])

    def delete(self, agent_id: str, request: Delete) -> None:
        chat = self._store.find(request.conversation_id)
        if not chat or chat["agent_id"] != agent_id:
            raise Refused("not_found", "There is no such chat.", conversation_id=request.conversation_id)
        if chat["is_deleted"]:
            return self._send_changes(agent_id, chat["change"] - 1)
        if reply := self._replies.get(chat["id"]):
            self._stop(reply, "stopped", "The chat was deleted.")
        self._store.delete(chat["id"])
        self._send_changes(agent_id, chat["change"])
        agent = self._agents.running(agent_id)
        if agent and agent.state != "offline":
            task = asyncio.create_task(self._forget(agent, chat["id"]))
            self._forgetting.add(task)
            task.add_done_callback(self._forgetting.discard)

    async def _forget(self, agent: Agent, chat_id: str) -> None:
        try:
            await agent.forget(chat_id)
        except Exception:
            log.exception("An agent couldn't forget a chat")

    def cancel(self, agent_id: str, request: Cancel) -> None:
        self._chat(agent_id, request.conversation_id)
        reply = self._replies.get(request.conversation_id)
        if reply and reply.id == request.message_id:
            self._stop(reply, "stopped", "You stopped this reply.")

    def changes(self, agent_id: str, after: int | None) -> dict:
        return self._store.changes(agent_id, after)

    def _chat(self, agent_id: str, chat_id: str):
        chat = self._store.find(chat_id)
        if not chat or chat["agent_id"] != agent_id:
            raise Refused("not_found", "There is no such chat.", conversation_id=chat_id)
        if chat["is_deleted"]:
            raise Refused("chat_deleted", "This chat was deleted.", conversation_id=chat_id)
        return chat

    def _free_agent(self, agent_id: str, ids: dict) -> Agent:
        agent = self._agents.running(agent_id)
        if not agent:
            raise Refused("agent_unavailable", "The agent isn't running.", **ids)
        if agent.state == "offline":
            raise Refused("agent_unavailable", f"{agent.name} can't be reached right now.", **ids)
        if ids["conversation_id"] in self._replies:
            raise Refused("busy", f"{agent.name} is still answering.", **ids)
        return agent

    # Replies

    def _start(
        self, agent: Agent, agent_id: str, chat_id: str, reply_id: str, message_id: str, device: Device, is_retry: bool = False
    ) -> None:
        text, history = self._store.message(message_id)["text"], self._store.turns_before(message_id)
        request = Request(chat_id, message_id, text, history, is_retry)
        reply = Reply(reply_id, agent_id, chat_id, self._store.find(chat_id)["title"], device.name)
        self._replies[chat_id] = reply
        reply.task = asyncio.create_task(self._write(agent, reply, request))
        reply.task.add_done_callback(lambda task: self._written(agent, reply, task))

    def interrupt(self, agent_id: str | None = None) -> None:
        """Ends an agent's replies, or everyone's, because the agent or the server is stopping."""
        for reply in list(self._replies.values()):
            if agent_id in (None, reply.agent_id):
                self._stop(reply, "interrupted", "The agent stopped before it was done.")

    async def _write(self, agent: Agent, reply: Reply, request: Request) -> None:
        length = 0
        async for event in agent.reply(request):
            if isinstance(event, Notice):
                notice = {"type": "notice", "text": event.text, "conversation_id": reply.chat_id}
                self._devices.send(reply.agent_id, notice)
                continue
            piece = event.text
            length += len(piece)
            if length > LONGEST_REPLY:
                raise ValueError("The reply is too long.")
            self._store.append(reply.id, piece)
            self._devices.send(
                reply.agent_id,
                {"type": "token", "conversation_id": reply.chat_id, "message_id": reply.id, "text": piece},
            )

    def _written(self, agent: Agent, reply: Reply, task: asyncio.Task) -> None:
        if task.cancelled():
            self._end(reply, "interrupted", "The reply was interrupted.")
        elif isinstance(error := task.exception(), AgentProblem):
            self._end(reply, "failed", str(error))
            if isinstance(error, AgentLost):
                agent.lost(str(error))
        elif error:
            log.error("A reply failed", exc_info=error)
            self._end(reply, "failed", "Something went wrong while answering.")
        else:
            self._end(reply, "done", None)

    def _stop(self, reply: Reply, state: str, reason: str) -> None:
        self._end(reply, state, reason)
        reply.task.cancel()

    def _end(self, reply: Reply, state: str, reason: str | None) -> None:
        """Does nothing if the reply has already ended, so every reply ends once."""
        if self._replies.get(reply.chat_id) is not reply:
            return
        del self._replies[reply.chat_id]
        change = self._store.finish(reply.chat_id, reply.id, state)
        done = {
            "type": "message_done",
            "conversation_id": reply.chat_id,
            "message_id": reply.id,
            "change": change,
            "state": state,
        }
        self._devices.send(reply.agent_id, done | ({"reason": reason} if reason else {}))
        self._send_changes(reply.agent_id, change - 1)

    # Telling the devices

    def _send_message(self, agent_id: str, message_id: str, change: int) -> None:
        row = self._store.message(message_id)
        message = {"type": "message", "conversation_id": row["chat_id"], "change": change, "message": to_message(row)}
        self._devices.send(agent_id, message)

    def _send_changes(self, agent_id: str, after: int) -> None:
        self._devices.send(agent_id, self._store.changes(agent_id, after))
