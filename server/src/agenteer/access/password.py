"""Agents' passwords. Each one only adds devices to its own agent."""

import asyncio
import hashlib
import hmac
import secrets

from agenteer.database import Database, now
from agenteer.encoding import base64url, from_base64url

SHORTEST = 12
WRONG_PER_DAY = 50
COMMON = {
    "123456789012", "1234567890123", "password1234", "password12345", "passwordpassword", "qwertyuiopas",
    "qwertyuiop123", "iloveyou1234", "administrator", "changeme1234", "letmeinletmein", "welcome12345",
}  # fmt: skip

# Each hash takes 32 MB, so strangers can't make the server do many at once.
_one_at_a_time = asyncio.Semaphore(1)


def problem(password: str, agent_name: str) -> str | None:
    """Why this password can't be used, or None."""
    if len(password) < SHORTEST:
        return f"Use at least {SHORTEST} characters."
    if len(password) > 1000:
        return "That password is too long."
    if password.lower() in COMMON or len(set(password)) < 4:
        return "That password is too easy to guess."
    if password.lower() == agent_name.lower():
        return "Don't use the agent's name."
    return None


async def save(database: Database, agent_id: str, password: str) -> None:
    salt = secrets.token_bytes(16)
    hashed = await asyncio.to_thread(_hash, password, salt)
    with database as db:
        db.execute(
            "UPDATE agents SET password_hash = ?, wrong_passwords = 0 WHERE id = ?",
            [f"{base64url(salt)}.{base64url(hashed)}", agent_id],
        )


def turn_off(database: Database, agent_id: str) -> None:
    with database as db:
        db.execute("UPDATE agents SET password_hash = NULL WHERE id = ?", [agent_id])


async def is_right(database: Database, agent_id: str, password: str) -> bool:
    async with _one_at_a_time:
        agent = database.one("SELECT password_hash FROM agents WHERE id = ?", agent_id)
        if not agent or not agent["password_hash"] or len(password) > 1000:
            return False
        salt, expected = map(from_base64url, agent["password_hash"].split("."))
        if hmac.compare_digest(await asyncio.to_thread(_hash, password, salt), expected):
            return True
        _count_wrong(database, agent_id)
        return False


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
        database.log("Password login was turned off after too many wrong passwords", agent_id)


def _hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26)
