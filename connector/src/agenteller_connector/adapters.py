"""Downloads what an agent needs to speak the Agent Client Protocol, if its makers have a ready-made program for it.

The exact file is chosen here and checked before it's used. The server can only ask for it by the agent's ID.
"""

import hashlib
import logging
import os
import platform
import shutil
import ssl
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

import certifi

from agenteller_connector import storage

TIMEOUT = 30  # seconds without any data
log = logging.getLogger(__name__)


class CantSetUp(Exception):
    """The text is for the user."""


@dataclass(frozen=True)
class Adapter:
    program: str
    """Its file's name, which is also its name in the archive. Nothing else is taken from there."""
    version: str
    address: str
    """Where the archives are."""
    archives: dict[str, tuple[str, str]]
    """For each kind of computer, the archive's name and its SHA-256."""

    @property
    def file(self) -> Path:
        name = self.program + (".exe" if sys.platform == "win32" else "")
        return storage.data_folder() / "adapters" / f"{self.program}-{self.version}" / name

    @property
    def is_available(self) -> bool:
        return this_computer() in self.archives


ADAPTERS = {
    "claude": Adapter(
        "claude-agent-acp",
        "0.120.1",
        "https://github.com/agentclientprotocol/claude-agent-acp/releases/download/v0.120.1/",
        {
            "linux-x64": ("claude-agent-acp-linux-x64.tar.gz", "2822464cf5d98510b2e46c8dee2586e0947236dc78f5e28d3cd47ea698a2327f"),
            "linux-arm64": ("claude-agent-acp-linux-arm64.tar.gz", "f6df703241e91656c9283fe3acfed5fcbd9137d419cf3e939e3f500356915972"),
            "linux-x64-musl": ("claude-agent-acp-linux-x64-musl.tar.gz", "bb2ce33e26b67b184c92902890e86a72692a33ba30f1789d1078b81fb86b8c0e"),
            "linux-arm64-musl": ("claude-agent-acp-linux-arm64-musl.tar.gz", "da0908b0f4454f705f235981ea934a2f8ec29f5083b956a4999dac47e34ee471"),
            "darwin-x64": ("claude-agent-acp-darwin-x64.zip", "f800e0484c9b55f1acd3dc3e1008c88289aca5eb11fe1e0bace77c0757edaebd"),
            "darwin-arm64": ("claude-agent-acp-darwin-arm64.zip", "5321eed994dba4b8cdf382fd7f81440de799751b8db9a5229a03e4850a299aa8"),
            "win32-x64": ("claude-agent-acp-windows-x64.zip", "feb1396b8a1d9db2b535350752d8f5529fd6f2da94f3d5b719b9f4b9e2522f6f"),
            "win32-arm64": ("claude-agent-acp-windows-arm64.zip", "dd7a90d8327012ca120a7c112afc4073b8dd86e4a47a0022fd094304424e423e"),
        },
    )
}  # fmt: skip


def this_computer() -> str:
    processor = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64", "arm64": "arm64"}.get(platform.machine().lower(), "other")
    is_musl = sys.platform == "linux" and platform.libc_ver()[0] != "glibc"
    return f"{sys.platform}-{processor}{'-musl' if is_musl else ''}"


def download(agent_id: str) -> None:
    """Takes a while, so it belongs in a thread. Raises `CantSetUp`."""
    adapter = ADAPTERS[agent_id]
    if not adapter.is_available:
        raise CantSetUp("There is no adapter for this kind of computer.")
    name, expected = adapter.archives[this_computer()]
    place = adapter.file.parent
    try:
        place.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=place.parent, prefix="unfinished-") as folder:
            archive, new = Path(folder) / name, Path(folder) / "new"
            if _fetch(adapter.address + name, archive) != expected:
                raise CantSetUp("The download wasn't the expected file, so it was thrown away.")
            new.mkdir()
            _take_out(archive, adapter.file.name, new / adapter.file.name)
            shutil.rmtree(place, ignore_errors=True)
            new.replace(place)
    except (OSError, tarfile.TarError, zipfile.BadZipFile, KeyError) as error:
        log.warning("The adapter couldn't be set up: %s", error)
        raise CantSetUp("The adapter couldn't be downloaded. Check this computer's internet connection and free space.") from error
    for old in place.parent.glob(f"{adapter.program}-*"):
        if old != place:
            shutil.rmtree(old, ignore_errors=True)


def _fetch(address: str, file: Path) -> str:
    """Returns the file's SHA-256."""
    trusted = ssl.create_default_context(cafile=certifi.where())
    found = hashlib.sha256()
    with urllib.request.urlopen(address, timeout=TIMEOUT, context=trusted) as answer, file.open("wb") as output:
        while piece := answer.read(1 << 20):
            found.update(piece)
            output.write(piece)
    return found.hexdigest()


def _take_out(archive: Path, name: str, file: Path) -> None:
    with file.open("wb") as output:
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive) as content, content.open(name) as program:
                shutil.copyfileobj(program, output)
        else:
            with tarfile.open(archive) as content, content.extractfile(name) as program:
                shutil.copyfileobj(program, output)
    os.chmod(file, 0o755)
