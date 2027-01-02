"""Keeps the connector running in the background, from when the computer starts. Uses what the system has for that."""

import os
import plistlib
import subprocess
import sys
from pathlib import Path

from agenteller_connector.known import search_path
from agenteller_connector.storage import Unusable

NAME = "agenteller-connector"
LABEL = "com.agenteller.connector"
COMMAND = [sys.executable, "-m", "agenteller_connector", "run", "--in-background"]


def start() -> None:
    """Sets it up, or restarts it if it's already there."""
    if sys.platform == "linux":
        _write(_unit(), unit_text(COMMAND, search_path()))
        _systemctl("daemon-reload")
        _systemctl("enable", NAME)
        _systemctl("restart", NAME)
    elif sys.platform == "darwin":
        content = {
            "Label": LABEL, "ProgramArguments": COMMAND, "EnvironmentVariables": {"PATH": search_path()},
            "RunAtLoad": True, "KeepAlive": {"SuccessfulExit": False},
        }  # fmt: skip
        _write(_plist(), plistlib.dumps(content).decode())
        _run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], may_fail=True)
        _run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(_plist())])
    else:
        raise Unusable("It can't run in the background on this system yet. Use: agenteller-connector run")


def stop() -> bool:
    """Also keeps it from starting with the computer. Returns whether it was set up."""
    file = _unit() if sys.platform == "linux" else _plist()
    if not file.exists():
        return False
    if sys.platform == "linux":
        _systemctl("disable", "--now", NAME)
        file.unlink()
        _systemctl("daemon-reload")
    else:
        _run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], may_fail=True)
        file.unlink()
    return True


def is_running() -> bool:
    if sys.platform == "linux":
        return _run(["systemctl", "--user", "is-active", NAME], may_fail=True) == 0
    return sys.platform == "darwin" and _run(["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"], may_fail=True) == 0


def waits_for_login() -> bool:
    """Whether Linux starts it only once the user has logged in, which on a server can be never."""
    if sys.platform != "linux":
        return False
    try:
        answer = subprocess.run(
            ["loginctl", "show-user", str(os.getuid()), "-P", "Linger"], capture_output=True, text=True, check=False
        )
    except OSError:
        return False
    return answer.stdout.strip() == "no"


def unit_text(command: list[str], path: str) -> str:
    return f"""[Unit]
Description=Agenteller connector
StartLimitIntervalSec=0

[Service]
ExecStart={" ".join(map(_quoted, command))}
Environment={_quoted("PATH=" + path, in_command=False)}
Restart=on-failure
RestartSec=5

[Install]
WantedBy=default.target
"""


def _quoted(text: str, in_command: bool = True) -> str:
    """As systemd reads it."""
    text = text.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    return f'"{text.replace("$", "$$") if in_command else text}"'


def _unit() -> Path:
    folder = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return folder / "systemd" / "user" / f"{NAME}.service"


def _plist() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _write(file: Path, text: str) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)


def _systemctl(*arguments: str) -> None:
    _run(["systemctl", "--user", *arguments])


def _run(command: list[str], may_fail: bool = False) -> int:
    try:
        done = subprocess.run(command, capture_output=True, text=True, check=False)
    except OSError as error:
        raise Unusable(f"{command[0]} isn't on this computer. Use: agenteller-connector run") from error
    if done.returncode and not may_fail:
        raise Unusable(f"It couldn't be set up in the background: {done.stderr.strip()}\nUse: agenteller-connector run")
    return done.returncode
