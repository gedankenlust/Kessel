"""Full-text search index (FTS5) for Kessel, parallel to the vector store."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from kessel.config import Settings, get_settings
from kessel.models import DocumentChunk

DEFAULT_DB_NAME = "search_index.db"


def _get_db_path(settings: Settings | None = None) -> Path:
    settings = settings or get_settings()
    settings.ensure_dirs()
    return settings.data_dir / DEFAULT_DB_NAME


def _init_connection(conn: sqlite3.Connection) -> None:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS chunks (id TEXT PRIMARY KEY, source TEXT, bucket TEXT)"
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(id, content)
    """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_source ON chunks(source)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_bucket ON chunks(bucket)")
    conn.commit()


class SearchIndex:
    """SQLite FTS5 wrapper for keyword-based retrieval."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._db_path = _get_db_path(self.settings)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self._db_path))
        _init_connection(conn)
        return conn

    def add(self, chunks: list[DocumentChunk]) -> None:
        """Add or update chunks in the FTS index."""
        if not chunks:
            return
        with self._connect() as conn:
            for chunk in chunks:
                conn.execute(
                    "INSERT OR REPLACE INTO chunks (id, source, bucket) VALUES (?, ?, ?)",
                    (chunk.id, chunk.source, chunk.bucket),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO chunks_fts (id, content) VALUES (?, ?)",
                    (chunk.id, chunk.content),
                )
            conn.commit()

    def delete_source(self, source: str) -> None:
        """Remove all chunks of a source."""
        with self._connect() as conn:
            rows = conn.execute("SELECT id FROM chunks WHERE source = ?", (source,)).fetchall()
            for (chunk_id,) in rows:
                conn.execute("DELETE FROM chunks_fts WHERE id = ?", (chunk_id,))
                conn.execute("DELETE FROM chunks WHERE id = ?", (chunk_id,))
            conn.commit()

    def reset(self) -> None:
        """Drop the entire index."""
        with self._connect() as conn:
            conn.execute("DROP TABLE IF EXISTS chunks_fts")
            conn.execute("DROP TABLE IF EXISTS chunks")
            conn.commit()

    def search(
        self,
        query: str,
        top_k: int = 10,
        filter_source: str | None = None,
        filter_bucket: str | None = None,
    ) -> list[dict[str, Any]]:
        """Search chunks by keywords and return ranked results.

        Each result contains ``id``, ``source``, ``bucket`` and ``rank``.
        """
        terms = " ".join(f'"{term}"' for term in query.split() if term)
        if not terms:
            return []

        sql = """
            SELECT c.id, c.source, c.bucket, f.content AS content, f.rank AS rank
            FROM chunks_fts AS f
            JOIN chunks AS c ON c.id = f.id
            WHERE f.content MATCH ?
        """
        params: list[Any] = [terms]

        if filter_source:
            sql += " AND c.source = ?"
            params.append(filter_source)
        if filter_bucket:
            sql += " AND c.bucket = ?"
            params.append(filter_bucket)

        sql += " ORDER BY rank LIMIT ?"
        params.append(top_k)

        with self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(sql, params).fetchall()
            return [dict(row) for row in rows]
