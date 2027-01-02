"""What the connector remembers: the server it's linked to, and its own key."""

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None


class Unusable(Exception):
    """Something in the connector's folder is wrong. The text is for the user."""


@dataclass
class Link:
    addresses: list[str]
    fingerprint: str
    """Of the server's certificate, which proves that it's the right server, whatever its address is."""
    key: str
    """Private, in PEM form."""


def folder() -> Path:
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "agenteller-connector"


def file() -> Path:
    return folder() / "link.json"


def load() -> Link | None:
    try:
        return Link(**json.loads(file().read_text()))
    except FileNotFoundError:
        return None
    except (ValueError, TypeError) as error:
        raise Unusable(f"{file()} can't be read. Link this computer again.") from error


def save(link: Link) -> None:
    """Written under another name first, so that a crash can't leave half a file."""
    folder().mkdir(parents=True, exist_ok=True)
    folder().chmod(0o700)
    unfinished = file().with_suffix(".new")
    unfinished.unlink(missing_ok=True)
    with open(os.open(unfinished, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as output:
        json.dump(asdict(link), output)
    unfinished.replace(file())


def only_one():
    """Returns something to keep while the connector runs, or None if another one is running already."""
    folder().mkdir(parents=True, exist_ok=True)
    lock = open(folder() / "running.lock", "w")
    if fcntl:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            return None
    return lock


def forget() -> bool:
    """Whether there was something to forget."""
    try:
        file().unlink()
    except FileNotFoundError:
        return False
    return True
