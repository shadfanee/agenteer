"""Any agent that speaks the Agent Client Protocol (https://agentclientprotocol.com), such as Claude Code or Gemini CLI.

Each chat is a session of the agent, which remembers what was said and can use its own tools. Agenteller gives it no access
to files or a terminal, and refuses when it asks for permission, because the app can't show that to the user yet.
"""

import asyncio
import logging
from abc import abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from importlib.metadata import version

from agenteller.agents.agent import Agent, AgentProblem, Event, Notice, Request, Text
from agenteller.agents.rpc import METHOD_NOT_FOUND, Pipe, PipeClosed, Rpc, RpcError

PROTOCOL = 1
LOGIN_NEEDED = -32000
START_TIME = 60  # seconds, because some agents load a lot first
OPEN_TIME = 120  # seconds, because a long chat can be sent again in full when it's loaded
STOP_TIME = 15  # seconds an agent has to stop a reply before the chat can go on
MOST_OPEN = 5  # chats that are kept open in the agent, if it can open closed ones again
LONGEST_SAID = 300  # characters of the agent's own words in a problem
log = logging.getLogger(__name__)


@dataclass(eq=False)
class Reply:
    """A reply that the agent is working on."""

    updates: asyncio.Queue[dict | None] = field(default_factory=asyncio.Queue)
    """Ends with None."""
    prompt: asyncio.Task | None = None
    is_stopped: bool = False
    was_refused: bool = False


class AcpAgent(Agent):
    _pipe: Pipe | None = None
    _rpc: Rpc | None = None
    _reading: asyncio.Task | None = None

    @abstractmethod
    async def open(self) -> Pipe:
        """Gets a new connection to the program. Raises `AgentProblem` if there is none."""

    # Starting and stopping

    async def start(self) -> None:
        self._replies: dict[str, Reply] = {}  # by session
        self._open_sessions: list[str] = []  # the one used last is at the end
        self._background: set[asyncio.Task] = set()
        self._can_load, self._can = False, set()
        self._pipe = await self.open()
        self._rpc = Rpc(self._pipe, self._on_notification, self._on_request)
        self._reading = asyncio.create_task(self._read())
        info = {"name": "agenteller", "title": "Agenteller", "version": version("agenteller")}
        hello = {"protocolVersion": PROTOCOL, "clientCapabilities": {}, "clientInfo": info}
        answer = await self._ask("initialize", hello, START_TIME)
        if answer.get("protocolVersion") != PROTOCOL:
            raise AgentProblem("It uses another version of the Agent Client Protocol than Agenteller.")
        abilities = _dict(answer.get("agentCapabilities"))
        sessions = _dict(abilities.get("sessionCapabilities"))
        self._can_load = abilities.get("loadSession") is True
        self._can = {name for name in ("resume", "close", "delete") if sessions.get(name) is not None}

    async def stop(self) -> None:
        reading, self._reading = self._reading, None
        pipe, self._pipe = self._pipe, None
        if reading:
            tasks = [reading, *self._background]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        if pipe:
            await pipe.close()

    async def _read(self) -> None:
        try:
            await self._rpc.run()
        except PipeClosed as closed:
            self.lost(str(closed))
        except Exception:
            log.exception("An agent's connection failed")
            self.lost("Something went wrong with its connection.")

    # Replies

    async def reply(self, request: Request) -> AsyncIterator[Event]:
        session, is_new = await self._session(request)
        if old := self._replies.get(session):  # one that was stopped, but the agent hasn't said so yet
            await asyncio.wait([old.prompt], timeout=STOP_TIME)
            if not old.prompt.done():
                raise AgentProblem(f"{self.name} is still busy with the reply you stopped. Try again in a moment.")
        reply = self._replies[session] = Reply()
        prompt = [{"type": "text", "text": _prompt(request, is_new)}]
        reply.prompt = self._in_background(self._rpc.request("session/prompt", {"sessionId": session, "prompt": prompt}))
        reply.prompt.add_done_callback(lambda task: self._prompt_ended(session, reply))
        try:
            async for event in self._events(reply):
                yield event
            self._check_ending(await self._answer(reply.prompt))
        finally:
            if not reply.prompt.done():
                reply.is_stopped = True
                self._in_background(self._rpc.notify("session/cancel", {"sessionId": session}))

    def _prompt_ended(self, session: str, reply: Reply) -> None:
        reply.updates.put_nowait(None)
        if self._replies.get(session) is reply:
            del self._replies[session]
        if not reply.prompt.cancelled():
            reply.prompt.exception()  # nobody waits for it after the user stopped the reply

    async def _events(self, reply: Reply) -> AsyncIterator[Event]:
        """The text, with an empty line where the agent did something else in between."""
        message_id, has_text, is_apart = None, False, False
        while (update := await reply.updates.get()) is not None:
            kind, content = update.get("sessionUpdate"), _dict(update.get("content"))
            if kind == "permission":
                yield Notice(
                    f"{self.name} asked for permission: {update['title']}. The app can't approve anything yet, so it was refused."
                )
            elif kind in ("tool_call", "plan"):
                is_apart = True
            elif kind == "agent_message_chunk" and isinstance(text := content.get("text"), str) and text:
                new_id = update.get("messageId")
                if has_text and (is_apart or new_id != message_id):
                    text = "\n\n" + text.lstrip("\n")
                message_id, has_text, is_apart = new_id, True, False
                yield Text(text)
        if not has_text and not reply.prompt.exception() and reply.prompt.result().get("stopReason") == "end_turn":
            raise AgentProblem(f"{self.name} finished without saying anything.")

    def _check_ending(self, answer: dict) -> None:
        problems = {
            "end_turn": "",
            "max_tokens": "The reply was cut off because it got too long.",
            "max_turn_requests": f"{self.name} stopped because it took too many steps.",
            "refusal": f"{self.name} refused to answer that.",
            "cancelled": f"{self.name} stopped before it was done.",
        }
        if problem := problems.get(answer.get("stopReason"), ""):
            raise AgentProblem(problem)

    # Sessions

    async def _session(self, request: Request) -> tuple[str, bool]:
        """The chat's session in the agent, and whether it's a new one that knows nothing about the chat."""
        session = self.sessions.get(request.chat_id)
        if session and (session in self._open_sessions or await self._open_again(session)):
            self._used(session)
            return session, False
        answer = await self._ask("session/new", self._place(), OPEN_TIME)
        session = answer.get("sessionId")
        if not isinstance(session, str) or not session:
            raise AgentProblem(f"{self.name} couldn't start a chat.")
        if self._pipe.asking_mode:
            await self._answer(self._make_it_ask(session))
        self.sessions.set(request.chat_id, session)
        self._used(session)
        return session, True

    async def _open_again(self, session: str) -> bool:
        method = "session/resume" if "resume" in self._can else "session/load" if self._can_load else None
        if not method:
            return False
        try:
            # What `load` sends again is ignored, because no reply is waiting for it.
            await self._rpc.request(method, {"sessionId": session, **self._place()}, OPEN_TIME)
            if self._pipe.asking_mode:
                await self._make_it_ask(session)
        except (RpcError, TimeoutError) as error:
            log.info("An agent couldn't open a chat again: %s", error)
            return False
        except PipeClosed as error:
            raise AgentProblem(f"The connection to {self.name} broke.") from error
        return True

    async def _make_it_ask(self, session: str) -> dict:
        """Some agents start in a mode where they allow everything themselves. If it can't be changed, there is no chat."""
        return await self._rpc.request("session/set_mode", {"sessionId": session, "modeId": self._pipe.asking_mode}, START_TIME)

    def _place(self) -> dict:
        return {"cwd": self._pipe.folder, "mcpServers": []}

    def _used(self, session: str) -> None:
        """Closes the chat that wasn't used for the longest time if there are many, because each can take a lot of memory."""
        if session in self._open_sessions:
            self._open_sessions.remove(session)
        self._open_sessions.append(session)
        if "close" not in self._can or not ("resume" in self._can or self._can_load):
            return
        idle = [other for other in self._open_sessions[:-1] if other not in self._replies]
        for other in idle[: max(0, len(self._open_sessions) - MOST_OPEN)]:
            self._open_sessions.remove(other)
            self._in_background(self._tell("session/close", other))

    async def forget(self, chat_id: str) -> None:
        session = self.sessions.get(chat_id)
        if not session or not self._rpc:
            return
        self.sessions.set(chat_id, None)
        if old := self._replies.get(session):
            await asyncio.wait([old.prompt], timeout=STOP_TIME)
        if session in self._open_sessions:
            self._open_sessions.remove(session)
            if "close" in self._can:
                await self._tell("session/close", session)
        if "delete" in self._can:
            await self._tell("session/delete", session)

    async def _tell(self, method: str, session: str) -> None:
        """For requests that can fail without anyone having to know."""
        try:
            await self._rpc.request(method, {"sessionId": session}, START_TIME)
        except (RpcError, TimeoutError, PipeClosed) as error:
            log.info("%s failed: %s", method, error)

    # What the agent sends

    def _on_notification(self, method: str, params: dict) -> None:
        reply = self._replies.get(params.get("sessionId")) if method == "session/update" else None
        if reply and not reply.is_stopped:
            reply.updates.put_nowait(_dict(params.get("update")))

    def _on_request(self, method: str, params: dict) -> dict:
        if method != "session/request_permission":
            raise RpcError(METHOD_NOT_FOUND, "Agenteller doesn't support this.")
        reply = self._replies.get(params.get("sessionId"))
        if not reply or reply.is_stopped:
            return {"outcome": {"outcome": "cancelled"}}
        if not reply.was_refused:  # said once for each reply, because an agent may try many times
            reply.was_refused = True
            title = _dict(params.get("toolCall")).get("title")
            title = _shortened(title) if isinstance(title, str) and title.strip() else "something it didn't describe"
            reply.updates.put_nowait({"sessionUpdate": "permission", "title": title})
        options = params.get("options") if isinstance(params.get("options"), list) else []
        for option in options:
            if _dict(option).get("kind") == "reject_once":
                return {"outcome": {"outcome": "selected", "optionId": option["optionId"]}}
        return {"outcome": {"outcome": "cancelled"}}

    # Helpers

    async def _ask(self, method: str, params: dict, seconds: float) -> dict:
        return await self._answer(self._rpc.request(method, params, seconds))

    async def _answer(self, asked) -> dict:
        """Waits for an answer, and puts what can go wrong in words for the user."""
        try:
            return await asked
        except TimeoutError as error:
            raise AgentProblem(f"{self.name} didn't answer in time.") from error
        except PipeClosed as error:
            raise AgentProblem(f"The connection to {self.name} broke.") from error
        except RpcError as error:
            if error.code == LOGIN_NEEDED:
                raise AgentProblem(f"{self.name} isn't signed in. Sign in to it on its own computer first.") from error
            said = _shortened(str(error))
            raise AgentProblem(f"{self.name} reported a problem: {said}" if said else f"{self.name} reported a problem.") from error

    def _in_background(self, work) -> asyncio.Task:
        """Kept here, or Python could drop it halfway."""
        task = asyncio.create_task(work)
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        return task


def _prompt(request: Request, is_new: bool) -> str:
    """The message, with what the agent doesn't know yet."""
    if is_new and request.history:
        said = "\n\n".join(f"{'User' if turn.sender == 'user' else 'You'}: {turn.text}" for turn in request.history)
        return f"This chat began earlier. What was said until now:\n\n{said}\n\n---\n\nMy new message:\n\n{request.text}"
    if request.is_retry and not is_new:
        return f"Please answer this message again. Your new answer replaces the last one:\n\n{request.text}"
    return request.text


def _dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def _shortened(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= LONGEST_SAID else text[:LONGEST_SAID] + "…"
