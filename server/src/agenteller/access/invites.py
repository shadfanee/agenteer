"""One-time invites that add a device to an agent."""

import hashlib
import json
import secrets
import time

from agenteller.database import Database
from agenteller.encoding import base64url

LIFETIME = 10 * 60  # seconds


def create(database: Database, agent_id: str, name: str, address: str, fingerprint: bytes) -> str:
    """Returns the token for the QR code. Only the invite's hash is kept."""
    invite = secrets.token_bytes(32)
    with database as db:
        db.execute("DELETE FROM invites WHERE expires < ?", [time.time()])
        db.execute("INSERT INTO invites VALUES (?, ?, ?)", [_hash(invite), agent_id, time.time() + LIFETIME])
    token = {
        "version": 1,
        "id": agent_id,
        "metadata": {"name": name, "address": address},
        "invite": base64url(invite),
        "fingerprint": base64url(fingerprint),
    }
    return base64url(json.dumps(token, ensure_ascii=False, separators=(",", ":")).encode())


def is_good(database: Database, agent_id: str, invite: bytes) -> bool:
    """Whether the invite could be used now. It stays unused."""
    return bool(
        database.one(
            "SELECT 1 FROM invites WHERE hash = ? AND agent_id = ? AND expires >= ?", _hash(invite), agent_id, time.time()
        )
    )


def use(database: Database, agent_id: str, invite: bytes) -> bool:
    """Whether the invite is good. It can't be used again after this."""
    with database as db:
        used = db.execute(
            "DELETE FROM invites WHERE hash = ? AND agent_id = ? AND expires >= ? RETURNING hash",
            [_hash(invite), agent_id, time.time()],
        ).fetchall()
    return bool(used)


def _hash(invite: bytes) -> bytes:
    return hashlib.sha256(invite).digest()
