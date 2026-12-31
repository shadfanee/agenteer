"""The devices that were added to each agent, known by their public keys."""

import sqlite3
import uuid

from agenteller.database import Database, now


def find(database: Database, agent_id: str, public_key: bytes) -> str | None:
    row = database.one("SELECT id FROM devices WHERE agent_id = ? AND public_key = ?", agent_id, public_key)
    return row and row["id"]


def add(database: Database, agent_id: str, public_key: bytes) -> str | None:
    """Returns the new device's ID, or None if the key is already used for another agent."""
    device_id = str(uuid.uuid4())
    try:
        with database as db:
            db.execute(
                """INSERT INTO devices (id, agent_id, public_key, name, added, last_connected)
                   VALUES (?, ?, ?, 'New device', ?, ?)""",
                [device_id, agent_id, public_key, now(), now()],
            )
    except sqlite3.IntegrityError:
        return None
    return device_id


def connected(database: Database, device_id: str, name: str, ip: str) -> None:
    with database as db:
        db.execute("UPDATE devices SET name = ?, ip = ?, last_connected = ? WHERE id = ?", [name, ip, now(), device_id])


def disconnected(database: Database, device_id: str) -> None:
    with database as db:
        db.execute("UPDATE devices SET last_connected = ? WHERE id = ?", [now(), device_id])


def remove(database: Database, device_id: str) -> None:
    with database as db:
        db.execute("DELETE FROM devices WHERE id = ?", [device_id])
