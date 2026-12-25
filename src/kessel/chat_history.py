"""Persistent chat history for Kessel."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import uuid4

from kessel.config import get_settings
from kessel.evidence import strip_markers

DEFAULT_DB_NAME = "chat_history.db"
_COLUMNS = ("session_id", "role", "content", "created_at")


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


@dataclass(frozen=True)
class Conversation:
    """One chat, named after its first question."""

    id: str
    title: str


def new_session_id() -> str:
    """Return the ID of a new, still empty chat."""
    return uuid4().hex


def get_conversations() -> list[Conversation]:
    """Return all chats, the most recently used one first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT session_id, (SELECT content FROM messages AS first "
            "WHERE first.session_id = messages.session_id ORDER BY id LIMIT 1) "
            "FROM messages GROUP BY session_id ORDER BY MAX(id) DESC"
        ).fetchall()
    return [Conversation(id=row[0], title=" ".join(strip_markers(row[1]).split())) for row in rows]


def clear_all() -> None:
    """Delete every chat."""
    with _connect() as conn:
        conn.execute("DELETE FROM messages")


def export_all() -> list[dict[str, str]]:
    """Return the messages of all chats, oldest first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT session_id, role, content, created_at FROM messages ORDER BY id"
        ).fetchall()
    return [dict(zip(_COLUMNS, row, strict=True)) for row in rows]


def replace_all(messages: list[dict[str, str]]) -> None:
    """Replace all chats in one step."""
    with _connect() as conn:
        conn.execute("DELETE FROM messages")
        conn.executemany(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            [tuple(message[column] for column in _COLUMNS) for message in messages],
        )
