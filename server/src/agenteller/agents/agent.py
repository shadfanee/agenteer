"""What Agenteller needs from any agent. Each kind of agent is a subclass."""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Callable


class Agent(ABC):
    def __init__(self, name: str, on_state: Callable[[str], None]) -> None:
        self.name = name
        self.state = "offline"
        self._on_state = on_state

    def set_state(self, state: str) -> None:
        """One of the states in docs/protocol.md. Tells the devices if it changed."""
        if state != self.state:
            self.state = state
            self._on_state(state)

    @abstractmethod
    async def start(self) -> None:
        """Gets the agent ready to answer."""

    @abstractmethod
    async def stop(self) -> None: ...

    @abstractmethod
    def reply(self, chat_id: str, text: str) -> AsyncIterator[str]:
        """Yields the reply piece by piece. It's canceled if the user stops it."""
