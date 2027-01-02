"""Gives computers the connector, so that one line installs it and links the computer.

It comes from this server, over the port that connectors use. The line has the fingerprint of the server's key, which curl
checks, so nobody in between can change what is installed. Nothing is given out unless a code is waiting to be used.
"""

import base64
import hashlib
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from starlette.requests import Request
from starlette.responses import FileResponse, PlainTextResponse, Response
from starlette.routing import Route

if TYPE_CHECKING:
    from agenteller.server import Host

PATH = "_connector"
SCRIPTS = Path(__file__).parent / "install"
FILES = Path(__file__).parents[3] / "connector" / "dist"
"""The built connector, and the packages it needs with their checksums. See the Dockerfile."""


def lines(host: "Host", address: str, code: str) -> dict[str, str] | None:
    """What to paste into a terminal, or None if the connector hasn't been built."""
    if not _wheel():
        return None
    get = f"--pinnedpubkey 'sha256//{_pin(host)}' https://{address}/{PATH}"
    return {
        "unix": f"curl -fsSk {get}/install.sh | sh -s -- {code}",
        "windows": f"$code = '{code}'; curl.exe -fsSk {get}/install.ps1 | Out-String | iex",
    }


def routes(host: "Host") -> list[Route]:
    async def script(request: Request) -> Response:
        address = request.headers.get("host", "")
        if not _is_open(host) or not re.fullmatch(r"[A-Za-z0-9.\-]+(:\d{1,5})?|\[[0-9A-Fa-f:.]+\](:\d{1,5})?", address):
            return Response(status_code=404)
        text = (SCRIPTS / request.url.path.rsplit("/", 1)[1]).read_text()
        for name, value in {"ADDRESS": address, "PIN": _pin(host), "WHEEL": _wheel().name}.items():
            text = text.replace(f"@{name}@", value)
        return PlainTextResponse(text)

    async def file(request: Request) -> Response:
        if not _is_open(host):
            return Response(status_code=404)
        is_wheel = request.url.path.endswith(".whl")
        return FileResponse(_wheel() if is_wheel else FILES / "requirements.txt")

    return [
        *(Route(f"/{PATH}/{name}", script) for name in ("install.sh", "install.ps1")),
        *(Route(f"/{PATH}/{name}", file) for name in ("connector.whl", "requirements.txt")),
    ]


def _is_open(host: "Host") -> bool:
    return bool(_wheel() and host.database.one("SELECT 1 FROM computer_codes WHERE expires >= ?", time.time()))


def _wheel() -> Path | None:
    return next(FILES.glob("*.whl"), None) if (FILES / "requirements.txt").is_file() else None


def _pin(host: "Host") -> str:
    """As curl wants it: of the public key, not of the whole certificate."""
    key = x509.load_pem_x509_certificate(host.certificate.file.read_bytes()).public_key()
    encoding, kind = serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
    return base64.b64encode(hashlib.sha256(key.public_bytes(encoding, kind)).digest()).decode()
