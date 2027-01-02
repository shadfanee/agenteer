"""Keeps the connector running in the background, from when the computer starts. Uses what the system has for that."""

import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path

from agenteller_connector import storage
from agenteller_connector.known import search_path
from agenteller_connector.storage import Unusable

if sys.platform == "win32":
    import winreg

NAME = "agenteller-connector"
LABEL = "com.agenteller.connector"
START_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
"""What Windows starts when the user signs in. Unlike a service or some tasks, it needs no administrator."""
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
        _stop_mac()
        _run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(_plist())])
    elif sys.platform == "win32":
        _stop_windows()
        quiet = [str(Path(sys.executable).with_name("pythonw.exe")), *COMMAND[1:]]  # without a window
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, START_KEY) as key:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, subprocess.list2cmdline(quiet))
        apart = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        subprocess.Popen(quiet, creationflags=apart, close_fds=True, cwd=Path.home())
    else:
        raise Unusable("It can't run in the background on this system yet. Use: agenteller-connector run")


def stop(from_inside: bool = False) -> bool:
    """Also keeps it from starting with the computer. Returns whether it was set up.

    `from_inside` is for the process that runs in the background, which ends by itself after this.
    """
    if sys.platform == "win32":
        if not from_inside:
            _stop_windows()
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, START_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, NAME)
        except FileNotFoundError:
            return False
        return True
    file = _unit() if sys.platform == "linux" else _plist()
    if not file.exists():
        return False
    if sys.platform == "linux":
        _systemctl("disable", *([] if from_inside else ["--now"]), NAME)
        file.unlink()
        _systemctl("daemon-reload")
    else:
        if from_inside:
            file.unlink()
            _run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], may_fail=True)
            return True
        _stop_mac()
        file.unlink()
    return True


def is_running() -> bool:
    if sys.platform == "linux":
        return _run(["systemctl", "--user", "is-active", NAME], may_fail=True) == 0
    if sys.platform == "win32":
        return _windows_process() is not None
    return sys.platform == "darwin" and _run(["launchctl", "print", f"gui/{os.getuid()}/{LABEL}"], may_fail=True) == 0


def process_file() -> Path:
    """Has the ID of the process that runs in the background, for Windows, which doesn't keep track of it."""
    return storage.folder() / "running.pid"


def _windows_process() -> int | None:
    """Only if it's really running, because Windows gives IDs to other programs later."""
    if lock := storage.only_one():
        lock.close()
        return None
    try:
        return int(process_file().read_text())
    except (FileNotFoundError, ValueError):
        return None


def _stop_windows() -> None:
    if (process := _windows_process()) is None:
        return
    _run(["taskkill", "/F", "/PID", str(process)], may_fail=True)  # its agents end with it
    for _ in range(50):
        if _windows_process() is None:
            return
        time.sleep(0.1)
    raise Unusable("The connector that's running couldn't be stopped.")


def _stop_mac() -> None:
    """Waits until it's gone, because launchctl doesn't, and can't start it again before that."""
    _run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"], may_fail=True)
    for _ in range(150):  # closing agents can take a while
        if not is_running():
            return
        time.sleep(0.1)
    raise Unusable("The connector that's running couldn't be stopped.")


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
