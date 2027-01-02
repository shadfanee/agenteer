"""The agents that can be opened on this computer.

Only the commands here and in the user's own agents.json are ever run. The server chooses one by its ID and can't send a
command, so somebody who breaks into it can't use it to run anything else.
"""

import json
import os
import re
import shutil
from dataclasses import dataclass, replace
from pathlib import Path

from agenteller_connector import storage

FOLDERS = ("~/.local/bin", "~/.npm-global/bin", "~/.bun/bin", "~/.cargo/bin", "/opt/homebrew/bin", "/usr/local/bin")
"""Where programs often are, because one that starts with the computer finds fewer than a terminal does."""


@dataclass(frozen=True)
class Known:
    id: str
    name: str
    command: tuple[str, ...]
    """Starts it so that it speaks its language. It's only offered if its program is on this computer."""
    language: str = "acp"
    """One that Agenteller speaks: `acp` for the Agent Client Protocol, or `claude` for Claude Code's own."""
    resume: str = ""
    """The option that continues an earlier session, if each one is opened as a process of its own."""
    asking_mode: str = ""
    """Its mode in which it always asks before it changes something, for an agent that may start in another one."""


CLAUDE = (
    "claude", "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
    "--include-partial-messages", "--permission-prompt-tool", "stdio", "--permission-mode", "default",
)  # fmt: skip
"""Claude Code in its own language, which Agenteller speaks too. In this mode it asks before it changes something."""
AGENTS = (
    Known("claude", "Claude Code", CLAUDE, "claude", resume="--resume"),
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


def find_all() -> list[Known]:
    """Those on this computer, with the whole path of their program. Only looks whether the files are there, and runs nothing."""
    return [
        replace(agent, command=(program, *agent.command[1:]))
        for agent in (*AGENTS, *_own())
        if (program := _where(agent.command[0]))
    ]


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
    if any(agent.id == agent_id for agent in AGENTS):
        raise ValueError(f"“{agent_id}” is already known")
    return Known(agent_id, name, tuple(command))
