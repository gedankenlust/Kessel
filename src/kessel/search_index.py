"""Full-text index (SQLite FTS5) kept in step with the vector store."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from kessel.config import Settings, get_settings
from kessel.evidence import source_title
from kessel.models import DocumentChunk
from kessel.stopwords import STOPWORDS

DEFAULT_DB_NAME = "search_index.db"


def query_terms(query: str) -> list[str]:
    """Split a query into lowercase search terms without filler words."""
    words = list(dict.fromkeys(re.findall(r"\w+", query.lower())))
    return [word for word in words if word not in STOPWORDS] or words


def _match_expression(query: str) -> str:
    # Prefix matching lets "Miete" find "Mietvertrag"-style inflections and compounds.
    return " OR ".join(
        f'"{term}"*' if len(term) > 3 else f'"{term}"' for term in query_terms(query)
    )


class SearchIndex:
    """Keyword retrieval plus a small key-value table describing the index."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.settings.ensure_dirs()
        self._db_path = self.settings.data_dir / DEFAULT_DB_NAME

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self._db_path))
        try:
            with conn:
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS chunks (id TEXT PRIMARY KEY, source TEXT, bucket TEXT)"
                )
                conn.execute(
                    "CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(id, content)"
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_source ON chunks(source)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_bucket ON chunks(bucket)")
                conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
                conn.execute(
                    "CREATE TABLE IF NOT EXISTS files (source TEXT PRIMARY KEY, stamp TEXT)"
                )
                yield conn
        finally:
            conn.close()

    def get_meta(self, key: str) -> str | None:
        """Read a value describing the index."""
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
            return None if row is None else str(row[0])

    def set_meta(self, key: str, value: str) -> None:
        """Store a value describing the index."""
        with self._connect() as conn:
            conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, value))

    def get_file_stamps(self) -> dict[str, str]:
        """Return the last seen state of every file in a watched folder."""
        with self._connect() as conn:
            return dict(conn.execute("SELECT source, stamp FROM files").fetchall())

    def set_file_stamp(self, source: str, stamp: str | None) -> None:
        """Remember the state of a watched file, or forget the file."""
        with self._connect() as conn:
            conn.execute("DELETE FROM files WHERE source = ?", (source,))
            if stamp is not None:
                conn.execute("INSERT INTO files (source, stamp) VALUES (?, ?)", (source, stamp))

    def add(self, chunks: Iterable[DocumentChunk]) -> None:
        """Add or replace chunks."""
        with self._connect() as conn:
            for chunk in chunks:
                # FTS5 has no unique constraint, so replacing means deleting first.
                conn.execute("DELETE FROM chunks_fts WHERE id = ?", (chunk.id,))
                conn.execute(
                    "INSERT OR REPLACE INTO chunks (id, source, bucket) VALUES (?, ?, ?)",
                    (chunk.id, chunk.source, chunk.bucket),
                )
                conn.execute(
                    "INSERT INTO chunks_fts (id, content) VALUES (?, ?)",
                    (chunk.id, f"{source_title(chunk.source)}\n{chunk.content}"),
                )

    def delete(self, ids: Iterable[str]) -> None:
        """Remove individual chunks."""
        with self._connect() as conn:
            for chunk_id in ids:
                conn.execute("DELETE FROM chunks_fts WHERE id = ?", (chunk_id,))
                conn.execute("DELETE FROM chunks WHERE id = ?", (chunk_id,))

    def delete_source(self, source: str) -> None:
        """Remove all chunks of a source."""
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM chunks_fts WHERE id IN (SELECT id FROM chunks WHERE source = ?)",
                (source,),
            )
            conn.execute("DELETE FROM chunks WHERE source = ?", (source,))

    def rename_bucket(self, old_name: str, new_name: str) -> None:
        """Move all chunks of one topic to another name."""
        with self._connect() as conn:
            conn.execute("UPDATE chunks SET bucket = ? WHERE bucket = ?", (new_name, old_name))

    def forget_files(self) -> None:
        """Forget all watched files, so that the next look reads them again."""
        with self._connect() as conn:
            conn.execute("DELETE FROM files")

    def move_source(self, source: str, bucket: str) -> None:
        """Assign all chunks of a source to another topic."""
        with self._connect() as conn:
            conn.execute("UPDATE chunks SET bucket = ? WHERE source = ?", (bucket, source))

    def reset(self) -> None:
        """Drop the entire index."""
        with self._connect() as conn:
            for table in ("chunks_fts", "chunks", "meta", "files"):
                conn.execute(f"DROP TABLE IF EXISTS {table}")

    def replace_chunks(self, chunks: Iterable[DocumentChunk]) -> None:
        """Fill the index anew, keeping what else is known about the library."""
        with self._connect() as conn:
            conn.execute("DELETE FROM chunks_fts")
            conn.execute("DELETE FROM chunks")
        self.add(chunks)

    def search(
        self,
        query: str,
        top_k: int = 10,
        filter_source: str | None = None,
        filter_bucket: str | None = None,
    ) -> dict[str, float]:
        """Return matching chunk IDs with a relevance from 0 to 1 relative to the best hit."""
        expression = _match_expression(query)
        if not expression:
            return {}

        sql = (
            "SELECT c.id, f.rank FROM chunks_fts AS f JOIN chunks AS c ON c.id = f.id "
            "WHERE f.content MATCH ?"
        )
        params: list[str | int] = [expression]
        if filter_source:
            sql += " AND c.source = ?"
            params.append(filter_source)
        if filter_bucket:
            sql += " AND c.bucket = ?"
            params.append(filter_bucket)
        sql += " ORDER BY f.rank LIMIT ?"
        params.append(top_k)

        with self._connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        # BM25 ranks are negative; the most negative one is the best match.
        best = min((rank for _, rank in rows), default=0.0)
        return {chunk_id: (rank / best if best else 0.0) for chunk_id, rank in rows}
