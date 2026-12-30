"""Storage for sessions and limits. Every read and write is scoped to one session.

SQLite needs no setup and suits one server. Postgres lets several servers share
the same sessions and limits, which serverless hosting needs.
"""
import hashlib
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = """
CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, last_seen DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS turns (
    id {auto_id}, session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    question TEXT NOT NULL, answer TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notes (
    session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (session, key));
CREATE TABLE IF NOT EXISTS traces (
    id {auto_id}, session TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    at DOUBLE PRECISION NOT NULL, kind TEXT NOT NULL, ms INTEGER NOT NULL, model_calls INTEGER NOT NULL,
    tokens INTEGER NOT NULL, tools TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS turns_session ON turns(session);
CREATE INDEX IF NOT EXISTS traces_session ON traces(session);
CREATE TABLE IF NOT EXISTS hits (bucket TEXT NOT NULL, at DOUBLE PRECISION NOT NULL);
CREATE INDEX IF NOT EXISTS hits_bucket ON hits(bucket, at);
"""
MAX_NOTES = 20
DAY = 86400


class SessionGone(Exception):
    """The session was deleted while a request was using it."""


class StorageUnavailable(Exception):
    """The database could not be used. The text names the error type only."""


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


class Store:
    """The queries, plus SQLite. PostgresStore replaces only the connection handling."""

    kind = "sqlite"

    def __init__(self, path: str, ttl_seconds: int):
        self.path, self.ttl = path, ttl_seconds
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA.format(auto_id="INTEGER PRIMARY KEY"))

    @contextmanager
    def _db(self) -> Iterator[Any]:
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            yield db
        except sqlite3.IntegrityError as error:
            raise SessionGone from error
        finally:
            db.close()

    @contextmanager
    def _locked(self, name: str) -> Iterator[Any]:
        """A transaction that no other holder of the same name can run at the same time."""
        with self._db() as db:
            db.execute("BEGIN IMMEDIATE")  # SQLite locks the whole file, so the name is not needed.
            yield db
            db.execute("COMMIT")

    def close(self) -> None:
        pass

    # Sessions. Only a hash of the token is stored, so a copy of the database
    # cannot be used to open anyone's conversation.
    def create_session(self) -> str:
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self._locked("cleanup") as db:
            db.execute("DELETE FROM sessions WHERE last_seen < ?", (now - self.ttl,))
            db.execute("DELETE FROM hits WHERE at < ?", (now - DAY,))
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
        with self._locked(f"notes:{session}") as db:
            others = db.execute(
                "SELECT COUNT(*) AS n FROM notes WHERE session = ? AND key <> ?", (session, key)
            ).fetchone()["n"]
            if others < MAX_NOTES:
                db.execute(
                    "INSERT INTO notes VALUES (?, ?, ?) ON CONFLICT (session, key) DO UPDATE SET value = excluded.value",
                    (session, key, value),
                )
        return others < MAX_NOTES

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
        with self._locked(f"hits:{bucket}") as db:
            db.execute("DELETE FROM hits WHERE bucket = ? AND at <= ?", (bucket, now - window_seconds))
            used = db.execute("SELECT COUNT(*) AS n FROM hits WHERE bucket = ?", (bucket,)).fetchone()["n"]
            if used < limit:
                db.execute("INSERT INTO hits VALUES (?, ?)", (bucket, now))
        return used < limit


class _Postgres:
    """Lets the queries above, written with SQLite's ? marks, run on Postgres."""

    def __init__(self, connection: psycopg.Connection):
        self.connection = connection

    def execute(self, sql: str, values: tuple = ()) -> psycopg.Cursor:
        # Postgres text cannot hold a NUL character, which a visitor can send.
        clean = [v.replace("\0", "") if isinstance(v, str) else v for v in values]
        return self.connection.execute(sql.replace("?", "%s"), clean)


class PostgresStore(Store):
    kind = "postgres"

    def __init__(self, url: str, ttl_seconds: int, timeout: float = 10):
        self.ttl = ttl_seconds
        self._ready, self._setup = False, threading.Lock()
        # Connections are opened when needed and checked before use, because a
        # serverless host can freeze this process until the database hangs up.
        # Prepared statements are off because poolers such as PgBouncer can break them.
        self.pool = ConnectionPool(
            url, min_size=0, max_size=5, timeout=timeout, max_idle=60, check=ConnectionPool.check_connection,
            kwargs={"row_factory": dict_row, "autocommit": True, "prepare_threshold": None, "connect_timeout": 10},
            open=True,
        )

    @contextmanager
    def _connect(self) -> Iterator[_Postgres]:
        try:
            with self.pool.connection() as connection:
                yield _Postgres(connection)
        except psycopg.errors.ForeignKeyViolation as error:
            raise SessionGone from error
        except psycopg.Error as error:
            # The driver's own text can contain what a visitor wrote.
            raise StorageUnavailable(type(error).__name__) from None

    @contextmanager
    def _db(self) -> Iterator[_Postgres]:
        # Set up on first use, so the app can still start and report its health
        # while the database is down.
        if not self._ready:
            with self._setup:
                if not self._ready:
                    with self._connect() as db, db.connection.transaction():
                        self._lock(db, "schema")
                        db.connection.execute(SCHEMA.format(auto_id="BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY"))
                    self._ready = True
        with self._connect() as db:
            yield db

    @staticmethod
    def _lock(db: _Postgres, name: str) -> None:
        db.execute("SELECT pg_advisory_xact_lock(hashtextextended(?, 0))", (name,))

    @contextmanager
    def _locked(self, name: str) -> Iterator[_Postgres]:
        with self._db() as db, db.connection.transaction():
            self._lock(db, name)
            yield db

    def close(self) -> None:
        self.pool.close()


def open_store(database_url: str, path: str, ttl_seconds: int) -> Store:
    return PostgresStore(database_url, ttl_seconds) if database_url else Store(path, ttl_seconds)
