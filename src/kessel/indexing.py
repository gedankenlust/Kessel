"""The one path through which content enters the store (CLI and desktop)."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from kessel.buckets import TopicAssigner
from kessel.embeddings import EmbeddingClient
from kessel.i18n import t
from kessel.models import DocumentChunk
from kessel.store import DocumentStore

Progress = Callable[[int, int], None]


class IndexOutdatedError(Exception):
    """Raised when stored vectors do not match the configured embedding model."""


def require_current_index(store: DocumentStore, embedder: EmbeddingClient) -> None:
    """Refuse to mix vectors of different embedding models."""
    if store.needs_rebuild(embedder.signature):
        raise IndexOutdatedError(t("error.index_outdated"))


class Indexer:
    """Embed chunks, sort them into topics and store them."""

    def __init__(self, store: DocumentStore, embedder: EmbeddingClient) -> None:
        require_current_index(store, embedder)
        self._store = store
        self._embedder = embedder
        self._topics = TopicAssigner.from_store(store, embedder.profile.topic_similarity)

    def add(self, chunks: Sequence[DocumentChunk], progress: Progress | None = None) -> int:
        """Store the chunks of one source and return how many were new.

        Sections that no longer exist in the source are removed, but only after the new
        ones are safely stored.
        """
        if not chunks:
            return 0
        source = chunks[0].source
        current = {chunk.id: chunk for chunk in chunks}
        stored = self._store.get_source_chunks(source)
        stored_ids = {chunk.id for chunk in stored}
        new = [chunk for chunk_id, chunk in current.items() if chunk_id not in stored_ids]

        if new:
            vectors = self._embedder.embed_documents(
                [chunk.content for chunk in new], progress=progress
            )
            topic = next((chunk.bucket for chunk in stored if chunk.bucket), None)
            topic = topic or self._topics.assign(new, vectors)
            self._store.add(
                new, vectors, buckets=[topic] * len(new), signature=self._embedder.signature
            )
        self._store.delete_ids([chunk_id for chunk_id in stored_ids if chunk_id not in current])
        return len(new)


def rebuild_index(
    store: DocumentStore, embedder: EmbeddingClient, progress: Progress | None = None
) -> int:
    """Re-embed everything with the configured model and sort it into topics again."""
    topics = TopicAssigner(embedder.profile.topic_similarity)
    return store.rebuild(
        embed=lambda texts: embedder.embed_documents(texts, progress=progress),
        signature=embedder.signature,
        assign=topics.assign_many,
    )
