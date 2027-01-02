"""The agents that can be opened on this computer.

Only the commands here and in the user's own agents.json are ever run. The server chooses one by its ID and can't send a
command, so somebody who breaks into it can't use it to run anything else.
"""

import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from agenteller_connector import storage
from agenteller_connector.adapters import ADAPTERS

FOLDERS = ("~/.local/bin", "~/.npm-global/bin", "~/.bun/bin", "~/.cargo/bin", "/opt/homebrew/bin", "/usr/local/bin")
"""Where programs often are, because one that starts with the computer finds fewer than a terminal does."""


@dataclass(frozen=True)
class Known:
    id: str
    name: str
    command: tuple[str, ...]
    """Starts it so that it speaks the Agent Client Protocol."""
    program: str = ""
    """What the user installed. If it's not there, the agent isn't offered at all."""
    install: str = ""
    """Gets what the command needs, if that's something else than the program."""
    path_variable: str = ""
    """Tells the command where the program is, so that it uses the user's own one."""
    asking_mode: str = ""
    """Its mode in which it always asks before it changes something, for an agent that may start in another one."""


@dataclass(frozen=True)
class Found:
    """An agent on this computer, and why it can't be opened yet, if so."""

    id: str
    name: str
    command: tuple[str, ...]
    problem: str = ""
    install: str = ""
    can_set_up: bool = False
    """Whether the connector can solve the problem by itself."""
    asking_mode: str = ""
    variables: dict[str, str] = field(default_factory=dict)


AGENTS = (
    Known(
        "claude", "Claude Code", ("claude-agent-acp",), "claude",
        "npm install -g --omit=optional @agentclientprotocol/claude-agent-acp", "CLAUDE_CODE_EXECUTABLE", "default",
    ),
    Known("codex", "Codex", ("codex-acp",), "codex", "npm install -g @agentclientprotocol/codex-acp"),
    Known("gemini", "Gemini CLI", ("gemini", "--acp"), asking_mode="default"),
    Known("hermes", "Hermes", ("hermes", "acp")),
    Known("openclaw", "OpenClaw", ("openclaw", "acp")),
    Known("opencode", "OpenCode", ("opencode", "acp")),
)  # fmt: skip


def search_path() -> str:
    folders = [*os.environ.get("PATH", "").split(os.pathsep), *(str(Path(folder).expanduser()) for folder in FOLDERS)]
    if node := shutil.which("node", path=os.pathsep.join(folders)):
        folders.append(str(Path(node).resolve().parent))  # where npm puts programs, even if only Node itself is linked
    return os.pathsep.join(dict.fromkeys(folder for folder in folders if folder))


def find_all() -> list[Found]:
    """Only looks whether the files are there, and runs nothing."""
    found = {}
    for agent in (*AGENTS, *_own()):
        program = _where(agent.program or agent.command[0])
        adapter = ADAPTERS.get(agent.id) if agent in AGENTS else None
        command = _where(agent.command[0])
        if not command and adapter and adapter.file.is_file():
            command = str(adapter.file)
        if not program:
            continue
        if command:
            variables = {agent.path_variable: program} if agent.path_variable else {}
            whole = (command, *agent.command[1:])
            found[agent.id] = Found(agent.id, agent.name, whole, asking_mode=agent.asking_mode, variables=variables)
        else:
            problem = f"{agent.name} needs its adapter, {agent.command[0]}."
            can_set_up = bool(adapter and adapter.is_available)
            found[agent.id] = Found(agent.id, agent.name, agent.command, problem, agent.install, can_set_up)
    return list(found.values())


def _where(program: str) -> str | None:
    return shutil.which(os.path.expanduser(program), path=search_path())


def own_file() -> Path:
    return storage.folder() / "agents.json"


def add_own(name: str, command: list[str]) -> str:
    """Returns the new agent's ID. Replaces one with the same name."""
    agent_id = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-")
    try:
        _read(agent_id, {"name": name, "command": command})
    except ValueError as error:
        raise storage.Unusable(f"That doesn't work: {error}.") from error
    if any(agent.id == agent_id for agent in AGENTS):
        raise storage.Unusable(f"{name} is already known. Choose another name.")
    if not _where(command[0]):
        raise storage.Unusable(f"There is no program {command[0]} on this computer.")
    _own()  # so that a broken file isn't overwritten
    _save_own(_read_file() | {agent_id: {"name": name, "command": command}})
    return agent_id


def remove_own(name: str) -> bool:
    """Whether there was one."""
    _own()
    listed = _read_file()
    kept = {agent_id: agent for agent_id, agent in listed.items() if name.lower() not in (agent_id, agent["name"].lower())}
    _save_own(kept)
    return kept != listed


def _read_file() -> dict:
    return json.loads(own_file().read_text(encoding="utf-8")) if own_file().exists() else {}


def _save_own(listed: dict) -> None:
    if not listed:
        return own_file().unlink(missing_ok=True)
    own_file().parent.mkdir(parents=True, exist_ok=True)
    unfinished = own_file().with_suffix(".new")
    unfinished.write_text(json.dumps(listed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    unfinished.replace(own_file())


def _own() -> list[Known]:
    """The user's own agents, which `agenteller-connector add` saves, such as {"atlas": {"name": "Atlas", "command": ["atlas", "--acp"]}}."""
    try:
        listed = json.loads(own_file().read_text(encoding="utf-8"))
        return [_read(agent_id, agent) for agent_id, agent in listed.items()]
    except FileNotFoundError:
        return []
    except (ValueError, AttributeError, KeyError, TypeError) as error:
        raise storage.Unusable(f"{own_file()} can't be used: {error}") from error


def _read(agent_id: str, agent: dict) -> Known:
    name, command = agent["name"], agent["command"]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", agent_id):
        raise ValueError(f"“{agent_id}” may only have small letters, digits and dashes")
    if not isinstance(name, str) or not 1 <= len(name) <= 60:
        raise ValueError(f"the name of “{agent_id}” must have 1 to 60 characters")
    if not isinstance(command, list) or not command or not all(isinstance(part, str) and part for part in command):
        raise ValueError(f'the command of “{agent_id}” must be a list, such as ["atlas", "--acp"]')
    return Known(agent_id, name, tuple(command))
