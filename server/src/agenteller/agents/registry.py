"""The agents the user has set up, and the ones that are running."""

import asyncio
import re
import sqlite3
import uuid
from collections.abc import Callable

from agenteller.agents.agent import Agent
from agenteller.agents.pretend import PretendAgent
from agenteller.database import Database

KINDS: dict[str, type[Agent]] = {"pretend": PretendAgent}
LARGEST_PHOTO = 300_000  # bytes


class NameTaken(Exception):
    pass


class Agents:
    def __init__(self, database: Database, on_state: Callable[[str, str], None]) -> None:
        """`on_state` is called with an agent's ID and its new state."""
        self._database = database
        self._on_state = on_state
        self._running: dict[str, Agent] = {}
        self._starting: dict[str, asyncio.Task] = {}
        self._reasons: dict[str, str] = {}
        """Why an agent is starting or stopping, for the logs."""

    # Profiles

    def find(self, agent_id: str) -> sqlite3.Row | None:
        return self._database.one("SELECT * FROM agents WHERE id = ?", agent_id)

    def find_by_path(self, path: str) -> sqlite3.Row | None:
        return self._database.one("SELECT * FROM agents WHERE path = ?", path)

    def all(self) -> list[sqlite3.Row]:
        return self._database.all("SELECT * FROM agents ORDER BY rowid")

    def add(self, name: str, connection: str) -> str:
        agent_id = str(uuid.uuid4())
        try:
            with self._database as db:
                db.execute(
                    "INSERT INTO agents (id, name, path, connection) VALUES (?, ?, ?, ?)",
                    [agent_id, name, self._new_path(name), connection],
                )
        except sqlite3.IntegrityError as error:
            raise NameTaken from error
        self._database.log("Agent added", agent_id, detail=f"It's called {name}.")
        self.start(agent_id, "It was just added.")
        return agent_id

    def rename(self, agent_id: str, name: str) -> None:
        """The path stays the same, so devices can still find the agent."""
        before = self.find(agent_id)["name"]
        try:
            with self._database as db:
                db.execute("UPDATE agents SET name = ? WHERE id = ?", [name, agent_id])
        except sqlite3.IntegrityError as error:
            raise NameTaken from error
        if agent := self._running.get(agent_id):
            agent.name = name
        if name != before:
            self._database.log(f"Agent renamed to {name}", agent_id, detail=f"It was called {before}. Its address stays the same.")

    def set_photo(self, agent_id: str, photo: bytes | None) -> None:
        with self._database as db:
            db.execute(
                "UPDATE agents SET photo = ?, photo_id = ? WHERE id = ?", [photo, photo and str(uuid.uuid4()), agent_id]
            )
        self._database.log("Photo changed" if photo else "Photo removed", agent_id)

    async def remove(self, agent_id: str) -> None:
        agent = self.find(agent_id)
        if not agent:
            return
        await self.stop(agent_id, "It's being removed.")
        with self._database as db:
            db.execute("DELETE FROM agents WHERE id = ?", [agent_id])
        self._database.log(f"{agent['name']} was removed", detail="Its devices and chats were deleted.")

    def _new_path(self, name: str) -> str:
        """Such as "home-server", or "home-server-2" if that's in use."""
        base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "agent"
        path, number = base, 2
        while self.find_by_path(path):
            path, number = f"{base}-{number}", number + 1
        return path

    # Running

    def running(self, agent_id: str) -> Agent | None:
        return self._running.get(agent_id)

    def state(self, agent_id: str) -> str:
        agent = self._running.get(agent_id)
        return agent.state if agent else "offline"

    def start_all(self) -> None:
        for agent in self.all():
            if agent["is_on"]:
                self.start(agent["id"], "The server started.")

    def start(self, agent_id: str, reason: str = "It was started in the console.") -> None:
        row = self.find(agent_id)
        if not row or agent_id in self._running:
            return
        self._remember_on(agent_id, True)
        self._reasons[agent_id] = reason
        agent = KINDS[row["connection"]](row["name"], lambda state: self._state_changed(agent_id, state))
        self._running[agent_id] = agent
        self._starting[agent_id] = asyncio.create_task(agent.start())

    async def stop(self, agent_id: str, reason: str = "It was stopped in the console.") -> None:
        self._remember_on(agent_id, False)
        await self._stop(agent_id, reason)

    async def stop_all(self) -> None:
        """For when the server stops. The agents start again with it."""
        for agent_id in list(self._running):
            await self._stop(agent_id, "The server is stopping.")

    async def _stop(self, agent_id: str, reason: str) -> None:
        agent = self._running.pop(agent_id, None)
        if agent:
            self._reasons[agent_id] = reason
            self._starting.pop(agent_id).cancel()
            await agent.stop()

    def _remember_on(self, agent_id: str, is_on: bool) -> None:
        with self._database as db:
            db.execute("UPDATE agents SET is_on = ? WHERE id = ?", [is_on, agent_id])

    def _state_changed(self, agent_id: str, state: str) -> None:
        texts = {
            "waking": "Agent is starting",
            "ready": "Agent is ready",
            "asleep": "Agent fell asleep",
            "offline": "Agent stopped",
        }
        detail = "Devices can chat with it now." if state == "ready" else self._reasons.pop(agent_id, "")
        self._database.log(texts.get(state, state), agent_id, detail=detail)
        self._on_state(agent_id, state)
