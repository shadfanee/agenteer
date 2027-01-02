"""The SQLite database. Everything runs on the event loop's thread, so one connection is enough."""

import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value ANY) STRICT;
CREATE TABLE IF NOT EXISTS admin (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    username TEXT NOT NULL,
    password_hash TEXT NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS sessions (
    hash BLOB PRIMARY KEY,
    created REAL NOT NULL,
    last_used REAL NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS agents (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    path TEXT NOT NULL UNIQUE,
    connection TEXT NOT NULL,
    settings TEXT NOT NULL DEFAULT '{}',
    is_on INTEGER NOT NULL DEFAULT 1,
    photo BLOB,
    photo_id TEXT,
    password_hash TEXT,
    wrong_passwords INTEGER NOT NULL DEFAULT 0,
    wrong_passwords_day TEXT
) STRICT;
CREATE TABLE IF NOT EXISTS devices (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL REFERENCES agents ON DELETE CASCADE,
    public_key BLOB NOT NULL UNIQUE,
    name TEXT NOT NULL,
    added TEXT NOT NULL,
    last_connected TEXT NOT NULL,
    ip TEXT NOT NULL DEFAULT ''
) STRICT;
CREATE TABLE IF NOT EXISTS invites (
    hash BLOB PRIMARY KEY,
    agent_id TEXT NOT NULL REFERENCES agents ON DELETE CASCADE,
    expires REAL NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS computers (
    id TEXT PRIMARY KEY,
    public_key BLOB NOT NULL UNIQUE,
    name TEXT NOT NULL,
    added TEXT NOT NULL,
    last_connected TEXT NOT NULL,
    ip TEXT NOT NULL DEFAULT ''
) STRICT;
CREATE TABLE IF NOT EXISTS computer_codes (
    hash BLOB PRIMARY KEY,
    expires REAL NOT NULL
) STRICT;
CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL REFERENCES agents ON DELETE CASCADE,
    title TEXT NOT NULL,
    created TEXT NOT NULL,
    last_used TEXT NOT NULL,
    change INTEGER NOT NULL,
    is_deleted INTEGER NOT NULL DEFAULT 0,
    is_pinned INTEGER NOT NULL DEFAULT 0,
    session TEXT
) STRICT;
CREATE TABLE IF NOT EXISTS messages (
    position INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL UNIQUE,
    chat_id TEXT NOT NULL REFERENCES chats ON DELETE CASCADE,
    sender TEXT NOT NULL,
    reply_to TEXT,
    text TEXT NOT NULL,
    date TEXT NOT NULL,
    state TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS messages_by_chat ON messages (chat_id, position);
CREATE TABLE IF NOT EXISTS logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    date TEXT NOT NULL,
    text TEXT NOT NULL,
    agent_id TEXT REFERENCES agents ON DELETE SET NULL,
    kind TEXT NOT NULL DEFAULT 'agent',
    detail TEXT NOT NULL DEFAULT ''
) STRICT;
"""
LOGS_KEPT = 5000

type LogKind = Literal["agent", "device", "security"]


def now() -> str:
    """The time as the protocol writes it: UTC, in whole seconds."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class Database:
    def __init__(self, file: Path | str) -> None:
        self.connection = sqlite3.connect(file, check_same_thread=False)  # the tests start the loop in another thread
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute("PRAGMA journal_mode = WAL")
        self.connection.execute("PRAGMA synchronous = NORMAL")
        self.connection.executescript(SCHEMA)
        with self.connection:
            if not self._has_column("logs", "kind"):
                self._add_log_kinds()
            if not self._has_column("logs", "detail"):
                self._add_log_details()
            if not self._has_column("devices", "ip"):
                self.connection.execute("ALTER TABLE devices ADD COLUMN ip TEXT NOT NULL DEFAULT ''")
            if not self._has_column("chats", "is_pinned"):
                self.connection.execute("ALTER TABLE chats ADD COLUMN is_pinned INTEGER NOT NULL DEFAULT 0")
            if not self._has_column("chats", "session"):
                self.connection.execute("ALTER TABLE chats ADD COLUMN session TEXT")
            if not self._has_column("agents", "settings"):
                self.connection.execute("ALTER TABLE agents ADD COLUMN settings TEXT NOT NULL DEFAULT '{}'")
            # Passwords kept in the older form can't be used anymore and have to be set again.
            self.connection.execute("UPDATE agents SET password_hash = NULL WHERE password_hash NOT LIKE '%.%.%'")
            self.connection.execute("INSERT OR IGNORE INTO meta VALUES ('store_id', ?), ('change', 0)", [str(uuid.uuid4())])

    def _has_column(self, table: str, name: str) -> bool:
        return any(column["name"] == name for column in self.connection.execute(f"PRAGMA table_info({table})"))

    def _add_log_kinds(self) -> None:
        """For a database from before logs had a kind. The old ones get theirs from their text."""
        self.connection.execute("ALTER TABLE logs ADD COLUMN kind TEXT NOT NULL DEFAULT 'agent'")
        self.connection.execute(
            """UPDATE logs SET kind = 'security' WHERE text IN ('Password set', 'Password turned off',
               'A device wasn''t let in', 'Password login was turned off after too many wrong passwords')"""
        )
        self.connection.execute(
            """UPDATE logs SET kind = 'device' WHERE agent_id IS NOT NULL AND text NOT LIKE 'Renamed to %'
               AND (text LIKE '% connected' OR text LIKE '% disconnected' OR text LIKE '% was removed')"""
        )

    def _add_log_details(self) -> None:
        """For a database from before logs had details. Words the old ones like the new ones."""
        self.connection.execute("ALTER TABLE logs ADD COLUMN detail TEXT NOT NULL DEFAULT ''")
        texts = {
            "Added": "Agent added",
            "Starting": "Agent is starting",
            "Ready": "Agent is ready",
            "Fell asleep": "Agent fell asleep",
            "Stopped": "Agent stopped",
        }
        for old, new in texts.items():
            self.connection.execute("UPDATE logs SET text = ? WHERE text = ? AND kind = 'agent'", [new, old])

    def __enter__(self) -> sqlite3.Connection:
        """`with database as db:` saves everything in the block, or nothing if it fails."""
        return self.connection.__enter__()

    def __exit__(self, *error) -> None:
        self.connection.__exit__(*error)

    def one(self, query: str, *values) -> sqlite3.Row | None:
        return self.connection.execute(query, values).fetchone()

    def all(self, query: str, *values) -> list[sqlite3.Row]:
        return self.connection.execute(query, values).fetchall()

    def meta(self, key: str):
        row = self.one("SELECT value FROM meta WHERE key = ?", key)
        return row and row["value"]

    def set_meta(self, key: str, value) -> None:
        with self as db:
            db.execute("INSERT INTO meta VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value", [key, value])

    def next_change(self) -> int:
        """Numbers a change to a chat. Call it inside `with`."""
        self.connection.execute("UPDATE meta SET value = value + 1 WHERE key = 'change'")
        return self.meta("change")

    def log(self, text: str, agent_id: str | None = None, kind: LogKind = "agent", detail: str = "") -> None:
        """`text` is what happened, and `detail` is more about it in full sentences, such as why."""
        with self as db:
            db.execute(
                "INSERT INTO logs (date, text, agent_id, kind, detail) VALUES (?, ?, ?, ?, ?)",
                [now(), text, agent_id, kind, detail],
            )
            db.execute("DELETE FROM logs WHERE id <= (SELECT MAX(id) FROM logs) - ?", [LOGS_KEPT])
