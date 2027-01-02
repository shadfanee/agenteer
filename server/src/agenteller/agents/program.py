"""An agent that a connector opens on its own computer, such as Claude Code. See computers.py."""

from typing import TYPE_CHECKING

from agenteller.agents.acp import AcpAgent
from agenteller.agents.rpc import Pipe

if TYPE_CHECKING:
    from agenteller.computers import Computers


class ProgramAgent(AcpAgent):
    """`settings` has the `computer`, the `program` as that computer calls it, and the `folder` it works in."""

    def __init__(self, computers: "Computers", *rest) -> None:
        super().__init__(*rest)
        self._computers = computers

    async def open(self) -> Pipe:
        return await self._computers.open(self.settings["computer"], self.settings["program"], self.settings["folder"])
