"""The console's one admin: the setup code that creates the account, the password, and who is signed in."""

import asyncio
import hashlib
import hmac
import secrets
import sqlite3
import time
import unicodedata

from agenteller.database import Database
from agenteller.encoding import base64url, from_base64url

CODE_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # without ones that look alike
ROUNDS = 2**15  # makes guessing slow
LONGEST_IDLE = 12 * 60 * 60  # seconds
LONGEST_SESSION = 7 * 24 * 60 * 60  # seconds


def exists(database: Database) -> bool:
    return database.one("SELECT 1 FROM admin") is not None


# The setup code


def new_setup_code(database: Database) -> str:
    """Replaces the code from before. Only its hash is kept, so it has to be shown now."""
    letters = "".join(secrets.choice(CODE_LETTERS) for _ in range(20))
    database.set_meta("setup_code", _code_hash(letters))
    return "-".join(letters[start : start + 5] for start in range(0, 20, 5))


def is_setup_code(database: Database, code: str) -> bool:
    kept = database.meta("setup_code")
    return kept is not None and hmac.compare_digest(kept, _code_hash(code))


def _code_hash(code: str) -> bytes:
    letters = "".join(letter for letter in code.upper() if letter.isalnum())
    return hashlib.sha256(letters.encode()).digest()


# The account


async def create(database: Database, code: str, username: str, password: str) -> bool:
    """Uses up the setup code. Returns False if it's wrong, or someone else was faster."""
    salt = secrets.token_bytes(16)
    slow = await asyncio.to_thread(_slow_hash, password, salt)
    if not is_setup_code(database, code):  # checked after the wait, because it may have been used in the meantime
        return False
    try:
        with database as db:
            db.execute("INSERT INTO admin VALUES (1, ?, ?)", [username, f"{base64url(salt)}.{base64url(slow)}"])
            db.execute("DELETE FROM meta WHERE key = 'setup_code'")
    except sqlite3.IntegrityError:
        return False
    return True


async def is_right(database: Database, username: str, password: str) -> bool:
    """Takes as long for a wrong username as for a wrong password, so strangers can't tell which it was."""
    row = database.one("SELECT * FROM admin")
    if not row:
        return False
    salt, kept = map(from_base64url, row["password_hash"].split("."))
    slow = await asyncio.to_thread(_slow_hash, password, salt)
    same_name = hmac.compare_digest(_plain(username), _plain(row["username"]))
    return hmac.compare_digest(slow, kept) and same_name


def reset(database: Database) -> str:
    """Removes the account and signs everyone out. Returns the code to set it up again."""
    with database as db:
        db.execute("DELETE FROM admin")
        db.execute("DELETE FROM sessions")
    return new_setup_code(database)


def _plain(username: str) -> bytes:
    return unicodedata.normalize("NFC", username.strip()).casefold().encode()


def _slow_hash(password: str, salt: bytes) -> bytes:
    text = unicodedata.normalize("NFC", password).encode()
    return hashlib.scrypt(text, salt=salt, n=ROUNDS, r=8, p=3, maxmem=64 * 1024 * 1024, dklen=32)


# Sessions


def start_session(database: Database) -> str:
    """Returns the token for the browser's cookie. Only its hash is kept."""
    token, moment = secrets.token_urlsafe(32), time.time()
    with database as db:
        db.execute(
            "DELETE FROM sessions WHERE created < ? OR last_used < ?", [moment - LONGEST_SESSION, moment - LONGEST_IDLE]
        )
        db.execute("INSERT INTO sessions VALUES (?, ?, ?)", [_token_hash(token), moment, moment])
    return token


def is_signed_in(database: Database, token: str | None) -> bool:
    if not token:
        return False
    moment = time.time()
    session = database.one(
        "SELECT * FROM sessions WHERE hash = ? AND created >= ? AND last_used >= ?",
        _token_hash(token), moment - LONGEST_SESSION, moment - LONGEST_IDLE,
    )  # fmt: skip
    if session and session["last_used"] < moment - 60:  # not on every request, because the console asks every second
        with database as db:
            db.execute("UPDATE sessions SET last_used = ? WHERE hash = ?", [moment, session["hash"]])
    return session is not None


def end_session(database: Database, token: str) -> None:
    with database as db:
        db.execute("DELETE FROM sessions WHERE hash = ?", [_token_hash(token)])


def _token_hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


class Attempts:
    """Makes everyone wait longer after each wrong attempt.

    It isn't counted per address, because in Docker every visitor seems to have the same one. The wait stays short, so
    that a stranger can't keep the admin out for long.
    """

    FREE = 3
    LONGEST_WAIT = 30  # seconds

    def __init__(self) -> None:
        self.one_at_a_time = asyncio.Lock()  # so that many at once can't get around the wait
        self._wrong = 0
        self._next = 0.0

    def wait(self) -> int:
        """How many seconds until the next attempt is allowed."""
        return max(0, -int(-(self._next - time.monotonic()) // 1))

    def was_wrong(self) -> None:
        self._wrong += 1
        if self._wrong >= self.FREE:
            self._next = time.monotonic() + min(2 ** min(self._wrong - self.FREE, 10), self.LONGEST_WAIT)

    def was_right(self) -> None:
        self._wrong, self._next = 0, 0.0
