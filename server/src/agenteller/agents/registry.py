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
        self._database.log("Added", agent_id)
        self.start(agent_id)
        return agent_id

    def rename(self, agent_id: str, name: str) -> None:
        """The path stays the same, so devices can still find the agent."""
        try:
            with self._database as db:
                db.execute("UPDATE agents SET name = ? WHERE id = ?", [name, agent_id])
        except sqlite3.IntegrityError as error:
            raise NameTaken from error
        if agent := self._running.get(agent_id):
            agent.name = name
        self._database.log(f"Renamed to {name}", agent_id)

    def set_photo(self, agent_id: str, photo: bytes | None) -> None:
        with self._database as db:
            db.execute(
                "UPDATE agents SET photo = ?, photo_id = ? WHERE id = ?", [photo, photo and str(uuid.uuid4()), agent_id]
            )

    async def remove(self, agent_id: str) -> None:
        agent = self.find(agent_id)
        if not agent:
            return
        await self.stop(agent_id)
        with self._database as db:
            db.execute("DELETE FROM agents WHERE id = ?", [agent_id])
        self._database.log(f"{agent['name']} was removed")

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
                self.start(agent["id"])

    def start(self, agent_id: str) -> None:
        row = self.find(agent_id)
        if not row or agent_id in self._running:
            return
        self._remember_on(agent_id, True)
        agent = KINDS[row["connection"]](row["name"], lambda state: self._state_changed(agent_id, state))
        self._running[agent_id] = agent
        self._starting[agent_id] = asyncio.create_task(agent.start())

    async def stop(self, agent_id: str) -> None:
        self._remember_on(agent_id, False)
        await self._stop(agent_id)

    async def stop_all(self) -> None:
        """For when the server stops. The agents start again with it."""
        for agent_id in list(self._running):
            await self._stop(agent_id)

    async def _stop(self, agent_id: str) -> None:
        agent = self._running.pop(agent_id, None)
        if agent:
            self._starting.pop(agent_id).cancel()
            await agent.stop()

    def _remember_on(self, agent_id: str, is_on: bool) -> None:
        with self._database as db:
            db.execute("UPDATE agents SET is_on = ? WHERE id = ?", [is_on, agent_id])

    def _state_changed(self, agent_id: str, state: str) -> None:
        texts = {"waking": "Starting", "ready": "Ready", "asleep": "Fell asleep", "offline": "Stopped"}
        self._database.log(texts.get(state, state), agent_id)
        self._on_state(agent_id, state)
