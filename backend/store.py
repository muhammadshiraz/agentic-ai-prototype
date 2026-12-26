"""SQLite storage. Every read and write is scoped to one session."""
import hashlib
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, last_seen REAL NOT NULL);
CREATE TABLE IF NOT EXISTS turns (
    id INTEGER PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    question TEXT NOT NULL, answer TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes (
    session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (session, key));
CREATE TABLE IF NOT EXISTS traces (
    id INTEGER PRIMARY KEY, session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    at REAL NOT NULL, kind TEXT NOT NULL, ms INTEGER NOT NULL, model_calls INTEGER NOT NULL,
    tokens INTEGER NOT NULL, tools TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS turns_session ON turns(session);
CREATE INDEX IF NOT EXISTS traces_session ON traces(session);
CREATE TABLE IF NOT EXISTS hits (bucket TEXT NOT NULL, at REAL NOT NULL);
CREATE INDEX IF NOT EXISTS hits_bucket ON hits(bucket, at);
"""
MAX_NOTES = 20


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Store:
    def __init__(self, path: str, ttl_seconds: int):
        self.path, self.ttl = path, ttl_seconds
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            yield db
        finally:
            db.close()

    # Sessions. Only a hash of the token is stored, so a copy of the database
    # cannot be used to open anyone's conversation.
    def create_session(self) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE last_seen < ?", (now - self.ttl,))
            db.execute("INSERT INTO sessions VALUES (?, ?)", (digest(token), now))
        return token

    def open_session(self, token: str) -> Optional[str]:
        """Return the session id for a live token and extend it, or None."""
        session, now = digest(token), time.time()
        with self._db() as db:
            changed = db.execute(
                "UPDATE sessions SET last_seen = ? WHERE id = ? AND last_seen >= ?", (now, session, now - self.ttl)
            ).rowcount
        return session if changed else None

    def delete_session(self, session: str) -> None:
        with self._db() as db:
            db.execute("DELETE FROM sessions WHERE id = ?", (session,))

    def add_turn(self, session: str, question: str, answer: str) -> None:
        with self._db() as db:
            db.execute("INSERT INTO turns (session, question, answer) VALUES (?, ?, ?)", (session, question, answer))

    def recent_turns(self, session: str, limit: int = 6) -> list[tuple[str, str]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT question, answer FROM turns WHERE session = ? ORDER BY id DESC LIMIT ?", (session, limit)
            ).fetchall()
        return [(r["question"], r["answer"]) for r in reversed(rows)]

    def save_note(self, session: str, key: str, value: str) -> bool:
        """Save or replace a note. Returns False when the session is full."""
        with self._db() as db:
            return bool(
                db.execute(
                    "INSERT INTO notes SELECT ?1, ?2, ?3 "
                    "WHERE (SELECT COUNT(*) FROM notes WHERE session = ?1 AND key <> ?2) < ?4 "
                    "ON CONFLICT (session, key) DO UPDATE SET value = excluded.value",
                    (session, key, value, MAX_NOTES),
                ).rowcount
            )

    def notes(self, session: str) -> dict[str, str]:
        with self._db() as db:
            rows = db.execute("SELECT key, value FROM notes WHERE session = ? ORDER BY key", (session,)).fetchall()
        return {r["key"]: r["value"] for r in rows}

    # Traces hold measurements only, never message text.
    def add_trace(self, session: str, kind: str, ms: int, model_calls: int, tokens: int, tools: list[str]) -> None:
        with self._db() as db:
            db.execute(
                "INSERT INTO traces (session, at, kind, ms, model_calls, tokens, tools) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (session, time.time(), kind, ms, model_calls, tokens, ",".join(tools)),
            )

    def traces(self, session: str, limit: int = 50) -> list[dict]:
        with self._db() as db:
            rows = db.execute(
                "SELECT at, kind, ms, model_calls, tokens, tools FROM traces WHERE session = ? ORDER BY id DESC LIMIT ?",
                (session, limit),
            ).fetchall()
        return [{**dict(r), "tools": [t for t in r["tools"].split(",") if t]} for r in rows]

    def allow(self, bucket: str, limit: int, window_seconds: int) -> bool:
        """Count one hit against a sliding window. Returns False when it is full."""
        now = time.time()
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM hits WHERE bucket = ? AND at <= ?", (bucket, now - window_seconds))
            used = db.execute("SELECT COUNT(*) FROM hits WHERE bucket = ?", (bucket,)).fetchone()[0]
            if used < limit:
                db.execute("INSERT INTO hits VALUES (?, ?)", (bucket, now))
            db.execute("DELETE FROM hits WHERE at < ?", (now - 86400,))
            db.execute("COMMIT")
        return used < limit
