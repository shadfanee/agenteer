"""Saves chats and their messages. Every change to a chat gets a number, so devices know what they missed."""

import json
import sqlite3

from agenteller.agents.agent import Turn
from agenteller.database import Database, now

TITLE_LENGTH = 60
LONGEST_MEMORY = 400_000  # characters of a chat that an agent is given with a new message
LARGEST_HISTORY = 900_000  # bytes, to stay under the protocol's 1 MB


class ChatStore:
    def __init__(self, database: Database) -> None:
        self._database = database

    def find(self, chat_id: str) -> sqlite3.Row | None:
        return self._database.one("SELECT * FROM chats WHERE id = ?", chat_id)

    def message(self, message_id: str) -> sqlite3.Row | None:
        return self._database.one("SELECT * FROM messages WHERE id = ?", message_id)

    def add_exchange(self, agent_id: str, chat_id: str, message_id: str, reply_id: str, text: str) -> tuple[int, int]:
        """Saves a message and its empty reply together, creating the chat if it's new. Returns both changes."""
        date = now()
        with self._database as db:
            first, second = self._database.next_change(), self._database.next_change()
            title = next((line.strip() for line in text.splitlines() if line.strip()), "New chat")[:TITLE_LENGTH]
            db.execute(
                """INSERT INTO chats (id, agent_id, title, created, last_used, change) VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT (id) DO UPDATE SET last_used = excluded.last_used, change = excluded.change""",
                [chat_id, agent_id, title, date, date, second],
            )
            insert = "INSERT INTO messages (id, chat_id, sender, reply_to, text, date, state) VALUES (?, ?, ?, ?, ?, ?, ?)"
            db.execute(insert, [message_id, chat_id, "user", None, text, date, "done"])
            db.execute(insert, [reply_id, chat_id, "agent", message_id, "", date, "writing"])
        return first, second

    def last_message(self, chat_id: str) -> sqlite3.Row | None:
        return self._database.one("SELECT * FROM messages WHERE chat_id = ? ORDER BY position DESC LIMIT 1", chat_id)

    def turns_before(self, message_id: str) -> tuple[Turn, ...]:
        """What was said in the chat before a message, oldest first. If it's very long, only the newest part."""
        rows = self._database.connection.execute(
            """SELECT sender, text FROM messages WHERE text != '' AND chat_id = (SELECT chat_id FROM messages WHERE id = ?)
               AND position < (SELECT position FROM messages WHERE id = ?) ORDER BY position DESC""",
            [message_id, message_id],
        )
        turns, length = [], 0
        for row in rows:
            length += len(row["text"])
            if length > LONGEST_MEMORY:
                break
            turns.append(Turn(row["sender"], row["text"]))
        return tuple(reversed(turns))

    def restart(self, chat_id: str, reply_id: str) -> int:
        """Empties a reply, to be written again."""
        date = now()
        with self._database as db:
            db.execute("UPDATE messages SET text = '', state = 'writing', date = ? WHERE id = ?", [date, reply_id])
            db.execute("UPDATE chats SET last_used = ? WHERE id = ?", [date, chat_id])
            return self._touch(db, chat_id)

    def append(self, message_id: str, text: str) -> None:
        with self._database as db:
            db.execute("UPDATE messages SET text = text || ? WHERE id = ?", [text, message_id])

    def finish(self, chat_id: str, message_id: str, state: str) -> int:
        with self._database as db:
            db.execute("UPDATE messages SET state = ? WHERE id = ?", [state, message_id])
            return self._touch(db, chat_id)

    def interrupt_all(self) -> None:
        """For replies that were being written when the server last stopped."""
        for row in self._database.all("SELECT id, chat_id FROM messages WHERE state = 'writing'"):
            self.finish(row["chat_id"], row["id"], "interrupted")

    def rename(self, chat_id: str, title: str) -> None:
        with self._database as db:
            db.execute("UPDATE chats SET title = ? WHERE id = ?", [title, chat_id])
            self._touch(db, chat_id)

    def pin(self, chat_id: str, is_pinned: bool) -> None:
        with self._database as db:
            db.execute("UPDATE chats SET is_pinned = ? WHERE id = ?", [is_pinned, chat_id])
            self._touch(db, chat_id)

    def delete(self, chat_id: str) -> None:
        """Only the ID is kept, so the chat can't come back."""
        with self._database as db:
            db.execute("DELETE FROM messages WHERE chat_id = ?", [chat_id])
            db.execute("UPDATE chats SET is_deleted = 1, title = '' WHERE id = ?", [chat_id])
            self._touch(db, chat_id)

    def _touch(self, db: sqlite3.Connection, chat_id: str) -> int:
        change = self._database.next_change()
        db.execute("UPDATE chats SET change = ? WHERE id = ?", [change, chat_id])
        return change

    # What devices are sent

    def changes(self, agent_id: str, after: int | None) -> dict:
        """The `chats` message with everything after a change, or the whole list if there is none."""
        rows = self._database.all(
            "SELECT * FROM chats WHERE agent_id = ? AND change > ? ORDER BY change", agent_id, after or 0
        )
        return {
            "type": "chats",
            "change": self._database.meta("change"),
            "complete": after is None,
            "changed": [
                {
                    "conversation_id": row["id"],
                    "title": row["title"],
                    "created": row["created"],
                    "last_used": row["last_used"],
                    "is_pinned": bool(row["is_pinned"]),
                    "change": row["change"],
                }
                for row in rows
                if not row["is_deleted"]
            ],
            "deleted": [row["id"] for row in rows if row["is_deleted"]],
        }

    def history(self, chat: sqlite3.Row, before: str | None, limit: int) -> dict | None:
        """The `history` message, or None if there is no such message to start before."""
        end = None
        if before:
            start = self._database.one("SELECT position FROM messages WHERE id = ? AND chat_id = ?", before, chat["id"])
            if not start:
                return None
            end = start["position"]
        rows = self._database.all(
            "SELECT * FROM messages WHERE chat_id = ? AND (? IS NULL OR position < ?) ORDER BY position DESC LIMIT ?",
            chat["id"], end, end, limit + 1,
        )  # fmt: skip
        messages, size = [], 0
        for row in rows[:limit]:
            message = to_message(row)
            size += len(json.dumps(message, ensure_ascii=False).encode())
            if messages and size > LARGEST_HISTORY:
                break
            messages.insert(0, message)
        answer = {
            "type": "history",
            "conversation_id": chat["id"],
            "change": chat["change"],
            "has_more": len(rows) > len(messages),
            "messages": messages,
        }
        return answer | ({"before": before} if before else {})


def to_message(row: sqlite3.Row) -> dict:
    """A saved message as devices see it."""
    message = {
        "message_id": row["id"],
        "sender": row["sender"],
        "text": row["text"],
        "date": row["date"],
        "state": row["state"],
    }
    return message | ({"reply_to": row["reply_to"]} if row["reply_to"] else {})
