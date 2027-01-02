"""The agents the user has set up, and the ones that are running."""

import asyncio
import json
import logging
import re
import sqlite3
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from agenteller.agents.agent import Agent, AgentProblem
from agenteller.agents.claude import ClaudeAgent
from agenteller.agents.options import Options
from agenteller.agents.pretend import PretendAgent
from agenteller.agents.program import ProgramAgent
from agenteller.agents.web_address import WebAddressAgent
from agenteller.computers import Computers
from agenteller.database import Database

KINDS: dict[str, type[Agent]] = {"pretend": PretendAgent, "address": WebAddressAgent}
LANGUAGES: dict[str, type[Agent]] = {"acp": ProgramAgent, "claude": ClaudeAgent}
"""How to talk to an agent on a computer. Its connector says which of these the agent speaks."""
LARGEST_PHOTO = 300_000  # bytes
PAUSES = (1, 2, 4, 8, 16, 30)  # seconds before each new try to reach an agent. The last one repeats.
STEADY = 60  # seconds a connection has to last before the pauses start over
log = logging.getLogger(__name__)


class NameTaken(Exception):
    pass


@dataclass(eq=False)
class Running:
    """An agent that is on, also while it can't be reached."""

    agent: Agent
    task: asyncio.Task = field(init=False)
    problem: str = ""
    """Why it can't be reached, for the user. Empty if it can."""
    try_now: asyncio.Event = field(default_factory=asyncio.Event)


class SavedSessions:
    """See `Sessions` in agent.py."""

    def __init__(self, database: Database) -> None:
        self._database = database

    def get(self, chat_id: str) -> str | None:
        row = self._database.one("SELECT session FROM chats WHERE id = ?", chat_id)
        return row and row["session"]

    def set(self, chat_id: str, session: str | None) -> None:
        with self._database as db:
            db.execute("UPDATE chats SET session = ? WHERE id = ?", [session, chat_id])


class Agents:
    def __init__(self, database: Database, on_state: Callable[[str, str], None]) -> None:
        """`on_state` is called with an agent's ID and its new state."""
        self._database = database
        self._on_state = on_state
        self.computers = Computers(database, self._computer_connected, self._computer_lost)
        self._running: dict[str, Running] = {}
        self._reasons: dict[str, str] = {}
        """Why an agent is starting or stopping, for the logs."""

    # Profiles

    def find(self, agent_id: str) -> sqlite3.Row | None:
        return self._database.one("SELECT * FROM agents WHERE id = ?", agent_id)

    def find_by_path(self, path: str) -> sqlite3.Row | None:
        return self._database.one("SELECT * FROM agents WHERE path = ?", path)

    def all(self) -> list[sqlite3.Row]:
        return self._database.all("SELECT * FROM agents ORDER BY rowid")

    def add(self, name: str, connection: str, settings: dict | None = None) -> str:
        agent_id = str(uuid.uuid4())
        try:
            with self._database as db:
                db.execute(
                    "INSERT INTO agents (id, name, path, connection, settings) VALUES (?, ?, ?, ?, ?)",
                    [agent_id, name, self._new_path(name), connection, json.dumps(settings or {})],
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
        if running := self._running.get(agent_id):
            running.agent.name = name
        if name != before:
            self._database.log(f"Agent renamed to {name}", agent_id, detail=f"It was called {before}. Its address stays the same.")

    def settings(self, agent_id: str) -> dict:
        """Can have secrets in it, so it's never shown as it is."""
        return json.loads(self.find(agent_id)["settings"])

    async def change_settings(self, agent_id: str, settings: dict) -> None:
        """Connects again with the new ones, if the agent is on."""
        if settings == self.settings(agent_id):
            return
        with self._database as db:
            db.execute("UPDATE agents SET settings = ? WHERE id = ?", [json.dumps(settings), agent_id])
            # The agent keeps its chats by folder. They go on in a new session, which is told what was said.
            db.execute("UPDATE chats SET session = NULL WHERE agent_id = ?", [agent_id])
        self._database.log("Connection changed", agent_id, detail="It connects again if it's running.")
        if agent_id in self._running:
            await self._stop(agent_id, "Its connection was changed.")
            self.start(agent_id, "Its connection was changed.")

    def change_options(self, agent_id: str, new: Options) -> None:
        """Counts at once, and nothing is interrupted."""
        settings = self.settings(agent_id) | new.model_dump()
        with self._database as db:
            db.execute("UPDATE agents SET settings = ? WHERE id = ?", [json.dumps(settings), agent_id])
        self._database.log("Settings changed", agent_id, detail="They say how long it stays open, and how many chats.")
        if running := self._running.get(agent_id):
            running.agent.settings = settings
            running.agent.options_changed()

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
        running = self._running.get(agent_id)
        return running and running.agent

    def state(self, agent_id: str) -> str:
        agent = self.running(agent_id)
        return agent.state if agent else "offline"

    def problem(self, agent_id: str) -> str:
        """Why an agent that is on can't be reached. Empty if it can, or if it's off."""
        running = self._running.get(agent_id)
        return running.problem if running else ""

    def start_all(self) -> None:
        for agent in self.all():
            if agent["is_on"]:
                self.start(agent["id"], "The server started.")

    def start(self, agent_id: str, reason: str = "It was started in the console.") -> None:
        """If it's on but can't be reached, it's tried again at once."""
        row = self.find(agent_id)
        if not row:
            return
        if running := self._running.get(agent_id):
            running.try_now.set()
            return
        self._remember_on(agent_id, True)
        self._reasons[agent_id] = reason
        settings = json.loads(row["settings"])
        details = row["name"], settings, lambda state: self._state_changed(agent_id, state), SavedSessions(self._database)
        kind = row["connection"]
        if kind == "program":
            agent = LANGUAGES[settings.get("language", "acp")](self.computers, *details)
        else:
            agent = KINDS[kind](*details)
        running = self._running[agent_id] = Running(agent)
        running.task = asyncio.create_task(self._keep_connected(agent_id, running))

    def _computer_connected(self, computer_id: str) -> None:
        """Its agents don't have to wait for their next try."""
        for running in self._running.values():
            if running.problem and running.agent.settings.get("computer") == computer_id:
                running.try_now.set()

    def _computer_lost(self, computer_id: str, reason: str) -> None:
        """Also tells the agents that are asleep, which wouldn't notice."""
        for running in self._running.values():
            if running.agent.settings.get("computer") == computer_id:
                running.agent.lost(reason)

    async def _keep_connected(self, agent_id: str, running: Running) -> None:
        """Starts the agent, and starts it again whenever it fails or its connection breaks."""
        agent, failures = running.agent, 0
        agent.set_state("waking")
        while True:
            running.try_now.clear()
            agent.forget_losses()
            ready_at = None
            try:
                await agent.start()
                ready_at = time.monotonic()
                running.problem = ""
                agent.set_state("ready")
                problem = await agent.until_lost()
            except AgentProblem as error:
                problem = str(error)
            except Exception:
                log.exception("An agent couldn't start")
                problem = "Something went wrong while starting it."
            if ready_at is not None and time.monotonic() - ready_at >= STEADY:
                failures = 0
            self._unreachable(agent_id, running, problem)
            await self._clean_up(agent)
            pause = PAUSES[min(failures, len(PAUSES) - 1)]
            failures += 1
            try:
                async with asyncio.timeout(pause):
                    await running.try_now.wait()
            except TimeoutError:
                pass

    def _unreachable(self, agent_id: str, running: Running, problem: str) -> None:
        """Logged only when something changed, because new tries can fail for days."""
        is_news = problem != running.problem
        running.problem = problem
        if running.agent.state != "offline":
            self._reasons[agent_id] = problem
            running.agent.set_state("offline")
        elif is_news:
            self._database.log("Agent can't be reached", agent_id, detail=problem)

    async def _clean_up(self, agent: Agent) -> None:
        try:
            await agent.stop()
        except Exception:
            log.exception("An agent didn't stop properly")

    async def stop(self, agent_id: str, reason: str = "It was stopped in the console.") -> None:
        self._remember_on(agent_id, False)
        await self._stop(agent_id, reason)

    async def stop_all(self) -> None:
        """For when the server stops. The agents start again with it."""
        for agent_id in list(self._running):
            await self._stop(agent_id, "The server is stopping.")

    async def _stop(self, agent_id: str, reason: str) -> None:
        running = self._running.pop(agent_id, None)
        if running:
            self._reasons[agent_id] = reason
            if running.agent.state == "offline":  # it couldn't be reached, so its state doesn't change
                self._database.log("Agent stopped", agent_id, detail=self._reasons.pop(agent_id))
            running.agent.set_state("offline")
            running.task.cancel()
            await asyncio.gather(running.task, return_exceptions=True)
            await self._clean_up(running.agent)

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
        if state == "offline" and self.problem(agent_id):
            texts["offline"] = "Agent can't be reached"
        detail = "Devices can chat with it now." if state == "ready" else "It opens again when someone writes to it." if state == "asleep" else self._reasons.pop(agent_id, "")
        self._database.log(texts.get(state, state), agent_id, detail=detail)
        self._on_state(agent_id, state)
