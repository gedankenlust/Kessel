"""Persistenter Chat-Verlauf für Kessel."""

from __future__ import annotations

import sqlite3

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


def add_message(role: str, content: str, session_id: str = "default") -> None:
    """Fügt eine Nachricht zum Verlauf hinzu."""
    with sqlite3.connect(_get_db_path()) as conn:
        _init_connection(conn)
        conn.execute(
            "INSERT INTO messages (session_id, role, content) VALUES (?, ?, ?)",
            (session_id, role, content),
        )
        conn.commit()


def get_messages(session_id: str = "default", limit: int | None = None) -> list[dict[str, str]]:
    """Liest Nachrichten einer Session chronologisch, optional begrenzt."""
    with sqlite3.connect(_get_db_path()) as conn:
        _init_connection(conn)
        conn.row_factory = sqlite3.Row
        sql = "SELECT role, content, created_at FROM messages WHERE session_id = ? ORDER BY id ASC"
        params: tuple[str, int] | tuple[str] = (session_id,)
        if limit:
            sql += " LIMIT ?"
            params = (session_id, limit)
        rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]


def clear_history(session_id: str = "default") -> None:
    """Löscht den Verlauf einer Session."""
    with sqlite3.connect(_get_db_path()) as conn:
        _init_connection(conn)
        conn.execute("DELETE FROM messages WHERE session_id = ?", (session_id,))
        conn.commit()


def get_sessions() -> list[str]:
    """Gibt alle vorhandenen Session-IDs zurück."""
    with sqlite3.connect(_get_db_path()) as conn:
        _init_connection(conn)
        rows = conn.execute(
            "SELECT DISTINCT session_id FROM messages ORDER BY session_id"
        ).fetchall()
        return [row[0] for row in rows]
