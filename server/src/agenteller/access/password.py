"""Agents' passwords. Each one only adds devices to its own agent.

A device never sends the password. It proves that it knows it, and gets proof that this server does too, as in
SCRAM-SHA-256 (RFC 5802 and 7677). What is kept here can check a device's proof, but can't be used to make one.
"""

import asyncio
import hashlib
import hmac
import secrets
import unicodedata
from dataclasses import dataclass

from agenteller.database import Database, now
from agenteller.encoding import base64url, from_base64url
from agenteller.messages import PasswordProof

SHORTEST = 12
WRONG_PER_DAY = 50
ROUNDS = 600_000  # makes guessing slow
PURPOSE = b"agent-password-v1"
COMMON = {
    "123456789012", "1234567890123", "password1234", "password12345", "passwordpassword", "qwertyuiopas",
    "qwertyuiop123", "iloveyou1234", "administrator", "changeme1234", "letmeinletmein", "welcome12345",
}  # fmt: skip


@dataclass(frozen=True)
class Context:
    """What a proof is made for, so that it's useless anywhere else."""

    nonce: bytes
    fingerprint: bytes


def is_allowed(database: Database) -> bool:
    """Whether devices can be added with passwords at all. If not, only invites work."""
    return database.meta("allows_passwords") != 0


def allow(database: Database, is_allowed: bool) -> None:
    database.set_meta("allows_passwords", int(is_allowed))


def problem(password: str, name: str) -> str | None:
    """Why this password can't be used, or None."""
    if len(password) < SHORTEST:
        return f"Use at least {SHORTEST} characters."
    if len(password) > 1000:
        return "That password is too long."
    if password.lower() in COMMON or len(set(password)) < 4:
        return "That password is too easy to guess."
    if password.lower() == name.lower():
        return "Don't use the name as the password."
    return None


async def save(database: Database, agent_id: str, password: str) -> None:
    salt = secrets.token_bytes(16)
    slow = await asyncio.to_thread(_slow_hash, password, salt)
    stored_key = hashlib.sha256(_hmac(slow, b"Client Key")).digest()
    kept = ".".join(map(base64url, (salt, stored_key, _hmac(slow, b"Server Key"))))
    with database as db:
        db.execute("UPDATE agents SET password_hash = ?, wrong_passwords = 0 WHERE id = ?", [kept, agent_id])


def turn_off(database: Database, agent_id: str) -> None:
    with database as db:
        db.execute("UPDATE agents SET password_hash = NULL WHERE id = ?", [agent_id])


def salt(database: Database, path: str) -> bytes:
    """The salt of the agent at this path. Without a password or an agent it's made up, so strangers can't tell."""
    agent = database.one("SELECT password_hash FROM agents WHERE path = ?", path)
    if agent and agent["password_hash"]:
        return from_base64url(agent["password_hash"].split(".")[0])
    return _hmac(database.meta("store_id").encode(), path.encode())[:16]


def check(database: Database, agent_id: str, attempt: PasswordProof, context: Context) -> bytes | None:
    """Returns this server's own proof if the device's is right, or None."""
    agent = database.one("SELECT password_hash FROM agents WHERE id = ?", agent_id)
    if not agent or not agent["password_hash"]:
        return None
    salt, stored_key, server_key = map(from_base64url, agent["password_hash"].split("."))
    text = PURPOSE + salt + context.nonce + attempt.nonce + context.fingerprint
    client_key = bytes(a ^ b for a, b in zip(attempt.proof, _hmac(stored_key, text), strict=True))
    if hmac.compare_digest(hashlib.sha256(client_key).digest(), stored_key):
        return _hmac(server_key, text)
    _count_wrong(database, agent_id)
    return None


def _count_wrong(database: Database, agent_id: str) -> None:
    today = now()[:10]
    with database as db:
        db.execute(
            """UPDATE agents SET wrong_passwords_day = ?,
               wrong_passwords = CASE WHEN wrong_passwords_day = ? THEN wrong_passwords + 1 ELSE 1 END WHERE id = ?""",
            [today, today, agent_id],
        )
    agent = database.one("SELECT wrong_passwords FROM agents WHERE id = ?", agent_id)
    if agent and agent["wrong_passwords"] >= WRONG_PER_DAY:
        turn_off(database, agent_id)
        detail = f"There were {WRONG_PER_DAY} wrong passwords today. Set a new one to use it again."
        database.log("Password turned off", agent_id, "security", detail)


def _slow_hash(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", unicodedata.normalize("NFC", password).encode(), salt, ROUNDS)


def _hmac(key: bytes, text: bytes) -> bytes:
    return hmac.digest(key, text, "sha256")
