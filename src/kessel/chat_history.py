"""Persistent chat history for Kessel."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from kessel.config import get_settings

DEFAULT_DB_NAME = "chat_history.db"


def _get_db_path() -> str:
    settings = get_settings()
    settings.ensure_dirs()
    return str(settings.data_dir / DEFAULT_DB_NAME)


def _init_connection(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            session_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_messages_session
        ON messages(session_id, created_at)
        """
    )
    conn.commit()


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Open the history database, commit on success and always close it."""
    conn = sqlite3.connect(_get_db_path())
    try:
        _init_connection(conn)
        with conn:
            yield conn
    finally:
        conn.close()


def add_message(role: str, content: str, session_id: str = "default") -> None:
    """Append a message to the history."""
    with _connect() as conn:
        conn.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            (session_id, role, content),
        )


def get_messages(session_id: str = "default", limit: int | None = None) -> list[dict[str, str]]:
    """Return messages in chronological order; ``limit`` keeps the most recent ones."""
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT role, content, created_at FROM messages WHERE session_id = ? "
            "ORDER BY id DESC LIMIT ?",
            (session_id, -1 if limit is None else limit),
        ).fetchall()
        return [dict(row) for row in reversed(rows)]


def clear_history(session_id: str = "default") -> None:
    """Delete the history of a session."""
    with _connect() as conn:
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))


def get_sessions() -> list[str]:
    """Return all known session IDs."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT DISTINCT session_id FROM messages ORDER BY session_id"
        ).fetchall()
        return [row[0] for row in rows]
