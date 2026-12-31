"""What the user chose during setup, saved between runs."""

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

DEFAULT_PORT = 8420
DEFAULT_DEVICE_PORT = 8443


@dataclass
class Settings:
    port: int = DEFAULT_PORT
    """Where the web console is."""
    device_port: int = DEFAULT_DEVICE_PORT
    """Where devices connect."""


def folder() -> Path:
    """Where the settings, the chats and the certificate are kept."""
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "agenteller"


def settings_file() -> Path:
    return folder() / "settings.json"


def load() -> Settings | None:
    """The saved settings, or None before the first setup."""
    try:
        saved = json.loads(settings_file().read_text())
    except FileNotFoundError:
        return None
    return Settings(
        port=parse_port(str(saved["port"])),
        device_port=parse_port(str(saved.get("device_port", DEFAULT_DEVICE_PORT))),
    )


def make_private(folder: Path) -> None:
    """Creates the folder if needed. Only this user can open it, because the chats in it aren't encrypted."""
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)


def save(settings: Settings) -> None:
    file = settings_file()
    make_private(file.parent)
    file.write_text(json.dumps(asdict(settings), indent=2) + "\n")


def parse_port(text: str) -> int:
    """Ports below 1024 are left out because they need administrator rights."""
    try:
        port = int(text)
    except ValueError:
        port = 0
    if not 1024 <= port <= 65535:
        raise ValueError("The port must be a number from 1024 to 65535.")
    return port
