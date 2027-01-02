"""Claude Code, in its own language: the JSON lines of `claude -p --input-format stream-json --output-format stream-json`.

It needs nothing besides the `claude` that the user has installed. Each chat is a process of its own, which a connector opens.
Claude Code saves its chats, so a closed one is opened again for the next message. As with other agents, permission is
always refused, because the app can't show the question to the user yet.
"""

import asyncio
import contextlib
import logging
import uuid
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from agenteller.agents import options
from agenteller.agents.agent import Agent, AgentProblem, Event, Notice, Request, Text
from agenteller.agents.options import Options
from agenteller.agents.rpc import Pipe, PipeClosed
from agenteller.agents.words import as_dict, prompt_for, shortened

if TYPE_CHECKING:
    from agenteller.computers import Computers

START_TIME = 60  # seconds
STOP_TIME = 15  # seconds it has to stop a reply before the chat can go on
ASKING_MODE = "default"
"""The mode in which it asks before it changes something. The connector starts it in this one."""
REFUSAL = "Agenteller can't ask the user for permission yet, so this was refused. Go on without it, or say what you need."
log = logging.getLogger(__name__)


class Conversation:
    """One open process, with at most one reply at a time."""

    def __init__(self, pipe: Pipe) -> None:
        self._pipe = pipe
        self.is_open = True
        self.idle = asyncio.Event()
        """Whether it isn't working on anything, also not on a reply that the user stopped."""
        self.idle.set()
        self.has_tasks = False
        """Whether something that it started in the background is still running."""
        self.messages: asyncio.Queue[dict | None] | None = None
        """What arrives for the reply that is being written. Ends with None if the process does."""
        self._answers: dict[str, asyncio.Future] = {}
        self._reading = asyncio.create_task(self._read())

    async def _read(self) -> None:
        try:
            while True:
                await self._handle(await self._pipe.receive())
        except PipeClosed:
            pass
        except Exception:
            log.exception("Claude Code sent something that wasn't understood")
        finally:
            self.is_open = False
            self.idle.set()
            for answer in self._answers.values():
                if not answer.done():
                    answer.set_exception(PipeClosed("It stopped."))
                    answer.exception()  # nobody may be waiting for it anymore, which is fine
            if self.messages:
                self.messages.put_nowait(None)

    async def _handle(self, message: dict) -> None:
        kind = message.get("type")
        if kind == "control_response":
            response = as_dict(message.get("response"))
            answer = self._answers.get(response.get("request_id"))
            if answer and not answer.done():
                answer.set_result(response)
            return
        if kind == "control_request":
            return await self._refuse(message)
        if kind == "system" and message.get("subtype") == "init":
            self.idle.clear()  # it can also start by itself, such as when something in the background is done
        if kind == "system" and message.get("subtype") == "background_tasks_changed":
            self.has_tasks = bool(message.get("tasks"))
        if self.messages:
            self.messages.put_nowait(message)
        if kind == "result":
            self.idle.set()

    async def _refuse(self, message: dict) -> None:
        request = as_dict(message.get("request"))
        answer = {"subtype": "error", "request_id": message.get("request_id"), "error": "Agenteller doesn't support this."}
        if request.get("subtype") == "can_use_tool":
            denied = {"behavior": "deny", "message": REFUSAL}
            answer = {"subtype": "success", "request_id": message.get("request_id"), "response": denied}
            if self.messages:
                self.messages.put_nowait(message)
        await self._pipe.send({"type": "control_response", "response": answer})

    async def ask(self, subtype: str) -> None:
        """Raises `PipeClosed`, or `TimeoutError` if there is no answer in time."""
        request_id = str(uuid.uuid4())
        answer = self._answers[request_id] = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(START_TIME):
                await self._pipe.send({"type": "control_request", "request_id": request_id, "request": {"subtype": subtype}})
                await answer
        finally:
            del self._answers[request_id]

    async def say(self, text: str) -> None:
        self.idle.clear()
        self.messages = asyncio.Queue()
        message = {"role": "user", "content": text}
        await self._pipe.send({"type": "user", "message": message, "parent_tool_use_id": None, "session_id": ""})

    async def stop_reply(self) -> None:
        """Closes it if it doesn't stop."""
        self.messages = None
        try:
            async with asyncio.timeout(STOP_TIME):
                await self.ask("interrupt")
                await self.idle.wait()
        except (TimeoutError, PipeClosed):
            await self.close()

    async def close(self) -> None:
        self._reading.cancel()
        await asyncio.gather(self._reading, return_exceptions=True)
        await self._pipe.close()


class ClaudeAgent(Agent):
    """`settings` has the `computer`, the `program` as that computer calls it, and the `folder` it works in."""

    def __init__(self, computers: "Computers", *rest) -> None:
        super().__init__(*rest)
        self._computers = computers
        self._open: dict[str, Conversation] = {}
        """By chat. The one used last is at the end."""
        self._unused: Conversation | None = None
        """The one from the start, for the next new chat."""
        self._stopping: set[asyncio.Task] = set()
        self._in_use = 0
        self._timer: asyncio.Task | None = None

    # Starting and stopping

    async def start(self) -> None:
        """Opens it once even if nobody has written yet, which shows whether it works."""
        self._unused = await self._begin(None)
        self._wait_for_idle()

    async def stop(self) -> None:
        if self._timer:
            self._timer.cancel()
        await self._close_all()

    async def _begin(self, session: str | None) -> Conversation:
        """Raises `PipeClosed` if it ends right away, such as when it doesn't know the session anymore."""
        settings = self.settings
        conversation = Conversation(
            await self._computers.open(settings["computer"], settings["program"], settings["folder"], session)
        )
        try:
            await conversation.ask("initialize")
        except PipeClosed as closed:
            await conversation.close()
            if session:
                raise
            raise AgentProblem(f"{self.name} stopped right after it was opened. Try `claude` on its computer.") from closed
        except TimeoutError as error:
            await conversation.close()
            raise AgentProblem(f"{self.name} didn't answer in time.") from error
        except asyncio.CancelledError:
            await conversation.close()
            raise
        return conversation

    async def _close_all(self) -> None:
        conversations = [*self._open.values(), *([self._unused] if self._unused else [])]
        self._open, self._unused = {}, None
        for task in self._stopping:
            task.cancel()
        await asyncio.gather(*self._stopping, *(one.close() for one in conversations), return_exceptions=True)

    def options_changed(self) -> None:
        if self.state == "ready" and not self._in_use:
            self._wait_for_idle()

    def _wait_for_idle(self) -> None:
        if self._timer:
            self._timer.cancel()
        minutes = Options.of(self.settings).close_after
        self._timer = asyncio.create_task(self._fall_asleep(minutes * options.MINUTE)) if minutes else None

    async def _fall_asleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
        while any(map(self._has_work, self._open.values())):
            await asyncio.sleep(seconds)
        self._timer = None  # so that a new message doesn't cancel it halfway. It gets a new process, and never a closed one
        self.set_state("asleep")
        await self._close_all()

    def _has_work(self, conversation: Conversation) -> bool:
        """Whether closing it would end something that the user wants to go on."""
        waits = Options.of(self.settings).waits_for_tasks
        return conversation.is_open and (not conversation.idle.is_set() or (waits and conversation.has_tasks))

    # Replies

    async def reply(self, request: Request) -> AsyncIterator[Event]:
        self._in_use += 1
        if self._timer:
            self._timer.cancel()
        conversation = None
        try:
            if self.state == "asleep":
                self.set_state("waking")
            try:
                conversation, is_new = await self._conversation(request)
            except AgentProblem as problem:
                if self.state == "waking":
                    self.lost(str(problem))
                raise
            if self.state == "waking":
                self.set_state("ready")
            await conversation.say(prompt_for(request, is_new))
            async for event in self._events(request.chat_id, conversation):
                yield event
        except PipeClosed as closed:
            raise AgentProblem(f"{self.name} stopped before it was done.") from closed
        finally:
            if conversation and conversation.is_open and not conversation.idle.is_set():
                stopping = asyncio.create_task(conversation.stop_reply())
                self._stopping.add(stopping)
                stopping.add_done_callback(self._stopping.discard)
            self._in_use -= 1
            if not self._in_use:
                self._wait_for_idle()

    async def _conversation(self, request: Request) -> tuple[Conversation, bool]:
        """The chat's own one, and whether it's new and knows nothing about the chat."""
        chat_id, session = request.chat_id, self.sessions.get(request.chat_id)
        conversation, is_new = self._open.get(chat_id), False
        if conversation and conversation.is_open:
            try:
                await asyncio.wait_for(conversation.idle.wait(), STOP_TIME)
            except TimeoutError:
                raise AgentProblem(f"{self.name} is still busy in this chat. Try again in a moment.") from None
        if not conversation or not conversation.is_open:
            conversation = None
            if session:
                with contextlib.suppress(PipeClosed):
                    conversation = await self._begin(session)
        if not conversation:
            unused, self._unused, is_new = self._unused, None, True
            conversation = unused if unused and unused.is_open else await self._begin(None)
        self._open.pop(chat_id, None)
        self._open[chat_id] = conversation
        await self._close_old()
        return conversation, is_new

    async def _close_old(self) -> None:
        idle = [chat_id for chat_id, one in list(self._open.items())[:-1] if not self._has_work(one)]
        for chat_id in idle[: max(0, len(self._open) - Options.of(self.settings).most_open)]:
            await self._open.pop(chat_id).close()

    async def _events(self, chat_id: str, conversation: Conversation) -> AsyncIterator[Event]:
        has_text = was_refused = is_signed_out = False
        while message := await conversation.messages.get():
            match message.get("type"):
                case "system" if message.get("subtype") == "init":
                    if message.get("permissionMode") != ASKING_MODE:
                        await conversation.close()
                        raise AgentProblem(f"{self.name} didn't start in the mode where it asks first, so it was closed.")
                    if isinstance(session := message.get("session_id"), str):
                        self.sessions.set(chat_id, session)
                case "stream_event" if not message.get("parent_tool_use_id"):  # those are from its helpers
                    event = as_dict(message.get("event"))
                    is_text_start = as_dict(event.get("content_block")).get("type") == "text"
                    if event.get("type") == "content_block_start" and is_text_start and has_text:
                        yield Text("\n\n")
                    delta = as_dict(event.get("delta"))
                    if delta.get("type") == "text_delta" and isinstance(text := delta.get("text"), str) and text:
                        has_text = True
                        yield Text(text)
                case "assistant":
                    is_signed_out = is_signed_out or message.get("error") == "authentication_failed"
                case "control_request" if not was_refused:  # said once for each reply, because it may try many times
                    was_refused = True
                    wanted = _wanted(as_dict(message.get("request")))
                    yield Notice(
                        f"{self.name} asked for permission: {wanted}. The app can't approve anything yet, so it was refused."
                    )
                case "result":
                    said = message.get("result") if isinstance(message.get("result"), str) else ""
                    if is_signed_out:
                        raise AgentProblem(f"{self.name} isn't signed in. Run `claude` on its computer and sign in there.")
                    if message.get("is_error"):
                        raise AgentProblem(f"{self.name} reported a problem: {shortened(said) or 'it stopped early.'}")
                    if not has_text and not said.strip():
                        raise AgentProblem(f"{self.name} finished without saying anything.")
                    if not has_text:  # such as the answer to a command like /context
                        yield Text(said)
                    return
        raise PipeClosed("It stopped.")

    async def forget(self, chat_id: str) -> None:
        """Claude Code still keeps the chat in its own history on that computer, like all others."""
        self.sessions.set(chat_id, None)
        if conversation := self._open.pop(chat_id, None):
            await conversation.close()


def _wanted(request: dict) -> str:
    """Such as "Write /home/me/notes.txt"."""
    details = as_dict(request.get("input"))
    detail = next((details[key] for key in ("command", "file_path", "url", "path") if isinstance(details.get(key), str)), "")
    return shortened(f"{request.get('tool_name') or 'something it did not describe'} {detail}")
