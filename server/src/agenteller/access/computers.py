"""The computers that were linked with a connector, known by their public keys."""

import hashlib
import json
import secrets
import time
import uuid

from agenteller.access.login import NotLetIn, is_signed
from agenteller.database import Database, now
from agenteller.encoding import base64url
from agenteller.messages import Login

LIFETIME = 10 * 60  # seconds
PURPOSE = b"connector-login-v1"
"""Different from a device's, so that neither can be used as the other."""


def create_code(database: Database, addresses: list[str], fingerprint: bytes) -> str:
    """What the user gives to the connector. It links one computer, and only its secret's hash is kept."""
    secret = secrets.token_bytes(32)
    with database as db:
        db.execute("DELETE FROM computer_codes WHERE expires < ?", [time.time()])
        db.execute("INSERT INTO computer_codes VALUES (?, ?)", [_hash(secret), time.time() + LIFETIME])
    code = {"version": 1, "addresses": addresses, "secret": base64url(secret), "fingerprint": base64url(fingerprint)}
    return base64url(json.dumps(code, separators=(",", ":")).encode())


def log_in(database: Database, login: Login, nonce: bytes, fingerprint: bytes) -> tuple[str, bool]:
    """Returns the computer's ID, and whether it was linked just now. Raises NotLetIn."""
    if not is_signed(login, PURPOSE + nonce + fingerprint):
        raise NotLetIn("Its signature was wrong.")
    if known := database.one("SELECT id FROM computers WHERE public_key = ?", login.public_key):
        return known["id"], False
    if login.invite is None:
        raise NotLetIn("It was never linked, or it has been removed.")
    computer_id = str(uuid.uuid4())
    with database as db:
        used = db.execute(
            "DELETE FROM computer_codes WHERE hash = ? AND expires >= ? RETURNING hash", [_hash(login.invite), time.time()]
        ).fetchall()
        if not used:
            raise NotLetIn("Its code had expired or was already used.")
        db.execute(
            "INSERT INTO computers (id, public_key, name, added, last_connected) VALUES (?, ?, 'New computer', ?, ?)",
            [computer_id, login.public_key, now(), now()],
        )
    return computer_id, True


def connected(database: Database, computer_id: str, name: str, ip: str) -> None:
    with database as db:
        db.execute("UPDATE computers SET name = ?, ip = ?, last_connected = ? WHERE id = ?", [name, ip, now(), computer_id])


def disconnected(database: Database, computer_id: str) -> None:
    with database as db:
        db.execute("UPDATE computers SET last_connected = ? WHERE id = ?", [now(), computer_id])


def remove(database: Database, computer_id: str) -> None:
    with database as db:
        db.execute("DELETE FROM computers WHERE id = ?", [computer_id])


def _hash(secret: bytes) -> bytes:
    return hashlib.sha256(secret).digest()
