"""What Agenteller needs from any agent. Each kind of agent is a subclass."""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Literal, Protocol


class AgentProblem(Exception):
    """Something the agent couldn't do. The text is shown to the user, so it's a full sentence without any secrets."""


class AgentLost(AgentProblem):
    """Raised during a reply when the agent is gone. It's then started again, as with `Agent.lost`."""


@dataclass(frozen=True)
class Turn:
    """An earlier message in a chat."""

    sender: Literal["user", "agent"]
    text: str


@dataclass(frozen=True)
class Request:
    """A message to answer."""

    chat_id: str
    message_id: str
    """The user's message. It's the same when the user asks for another reply to it."""
    text: str
    history: tuple[Turn, ...] = ()
    """What was said before, oldest first, for agents that don't remember chats themselves. Very old messages are left out."""
    is_retry: bool = False
    """Whether the agent was asked this before, and the new reply replaces the old one."""


@dataclass(frozen=True)
class Text:
    """The next piece of a reply, in Markdown."""

    text: str


@dataclass(frozen=True)
class Notice:
    """Something to tell the user that isn't part of the reply."""

    text: str


type Event = Text | Notice
"""What can happen during a reply. Tool activity and approvals are added here once the app can show them."""


class Sessions(Protocol):
    """Which of the agent's own sessions belongs to a chat, for agents that remember chats themselves. Kept between runs."""

    def get(self, chat_id: str) -> str | None: ...
    def set(self, chat_id: str, session: str | None) -> None: ...


class Agent(ABC):
    def __init__(self, name: str, settings: dict, on_state: Callable[[str], None], sessions: Sessions | None = None) -> None:
        """`settings` is what this kind of agent needs to be reached, such as an address."""
        self.name = name
        self.settings = settings
        self.sessions = sessions
        self.state = "offline"
        self._on_state = on_state
        self._lost: asyncio.Queue[str] = asyncio.Queue()

    def set_state(self, state: str) -> None:
        """One of the states in docs/protocol.md. Tells the devices if it changed.

        The registry sets `waking`, `ready` and `offline`. An agent only sets a state itself if it can fall asleep.
        """
        if state != self.state:
            self.state = state
            self._on_state(state)

    def lost(self, reason: str) -> None:
        """For the agent to call when its connection breaks. It's then stopped, and started again after a pause."""
        self._lost.put_nowait(reason)

    async def until_lost(self) -> str:
        """Waits until the connection breaks, and returns why."""
        return await self._lost.get()

    def forget_losses(self) -> None:
        """Before a new start, so that an old connection can't end the new one."""
        self._lost = asyncio.Queue()

    def options_changed(self) -> None:
        """The user changed something in `settings` that doesn't need a new connection."""

    @abstractmethod
    async def start(self) -> None:
        """Returns once the agent can answer. Raises `AgentProblem` if it can't be reached, and is then tried again."""

    @abstractmethod
    async def stop(self) -> None:
        """Also called after a failed start, and can be called twice."""

    @abstractmethod
    def reply(self, request: Request) -> AsyncIterator[Event]:
        """Yields the reply piece by piece. It's canceled if the user stops it. Raises `AgentProblem` if it fails."""

    async def forget(self, chat_id: str) -> None:
        """The user deleted this chat. For agents that keep chats themselves. Not called while the agent is offline."""
