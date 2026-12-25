"""ChromaDB-backed storage for chunks and their embeddings."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Iterable, Iterator, Sequence
from itertools import islice
from typing import Any, TypeVar

import chromadb
import numpy as np
from chromadb.api.models.Collection import Collection
from chromadb.config import Settings as ChromaSettings

from kessel.config import Settings, get_settings
from kessel.models import DocumentChunk, SourceInfo
from kessel.search_index import SearchIndex

DEFAULT_COLLECTION_NAME = "kessel"
_REBUILD_COLLECTION_NAME = "kessel-rebuild"
_UNKNOWN_BUCKET = "unknown"
_SIGNATURE_KEY = "embedding_signature"
_NAMED_TOPICS_KEY = "named_topics"
_BATCH_SIZE = 1000

_T = TypeVar("_T")

# Chroma registers a new connection before it is usable, and the desktop app opens the store
# from several threads at once. The lock also keeps readers from recreating the collection
# while a rebuild swaps it.
_open_lock = threading.RLock()


def _batched(items: Iterable[_T]) -> Iterator[list[_T]]:
    """Split work into batches small enough for Chroma's per-call limit."""
    iterator = iter(items)
    while batch := list(islice(iterator, _BATCH_SIZE)):
        yield batch


def _where(source: str | None, bucket: str | None) -> dict[str, Any] | None:
    conditions: list[dict[str, Any]] = []
    if source:
        conditions.append({"source": source})
    if bucket:
        conditions.append({"bucket": bucket})
    if not conditions:
        return None
    return conditions[0] if len(conditions) == 1 else {"$and": conditions}


def _to_chunk(chunk_id: str, content: str, metadata: dict[str, Any]) -> DocumentChunk:
    return DocumentChunk(
        id=chunk_id,
        source=str(metadata.get("source", "")),
        content=content,
        index=int(metadata.get("index", 0)),
        bucket=metadata.get("bucket"),
        **({"created_at": metadata["created_at"]} if metadata.get("created_at") else {}),
    )


class DocumentStore:
    """Vector store and keyword index behind one interface."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client: Any | None = None
        self._collection: Collection | None = None
        self._search_index: SearchIndex | None = None

    @property
    def search_index(self) -> SearchIndex:
        """The keyword index."""
        if self._search_index is None:
            self._search_index = SearchIndex(self.settings)
        return self._search_index

    @property
    def client(self) -> Any:
        """The Chroma client."""
        with _open_lock:
            if self._client is None:
                self._client = chromadb.PersistentClient(
                    path=str(self.settings.chroma_dir),
                    settings=ChromaSettings(anonymized_telemetry=False),
                )
            return self._client

    @property
    def collection(self) -> Collection:
        """The collection holding all chunks."""
        with _open_lock:
            if self._collection is None:
                self._recover_interrupted_rebuild()
                self._collection = self._create_collection(DEFAULT_COLLECTION_NAME)
            return self._collection

    def _create_collection(self, name: str) -> Collection:
        collection: Collection = self.client.get_or_create_collection(
            name=name, metadata={"hnsw:space": "cosine"}
        )
        return collection

    def _recover_interrupted_rebuild(self) -> None:
        """Finish a rebuild that was killed after the old collection had been dropped."""
        names = {collection.name for collection in self.client.list_collections()}
        if _REBUILD_COLLECTION_NAME in names and DEFAULT_COLLECTION_NAME not in names:
            rebuilt = self.client.get_collection(_REBUILD_COLLECTION_NAME)
            rebuilt.modify(name=DEFAULT_COLLECTION_NAME)

    # -- embedding compatibility ------------------------------------------------------------

    def needs_rebuild(self, signature: str) -> bool:
        """Return whether stored vectors come from a different embedding setup."""
        return self.count() > 0 and self.search_index.get_meta(_SIGNATURE_KEY) != signature

    def rebuild(
        self,
        embed: Callable[[Sequence[DocumentChunk]], list[list[float]]],
        signature: str,
        assign: Callable[[list[DocumentChunk], list[list[float]]], list[str]],
    ) -> int:
        """Re-embed every stored chunk, keeping the old index until the new one is complete.

        Topics are kept, except for indexes from before 0.2, which scattered single
        documents across many topics: those are sorted again with ``assign``.
        """
        chunks = [
            chunk
            for source in self.list_sources()
            for chunk in _without_redundant_tails(self.get_source_chunks(source))
        ]
        vectors = embed(chunks)
        if self.search_index.get_meta(_SIGNATURE_KEY) is None:
            for chunk, bucket in zip(chunks, assign(chunks, vectors), strict=True):
                chunk.bucket = bucket

        self.replace_all(chunks, vectors, signature)
        return len(chunks)

    def replace_all(
        self, chunks: Sequence[DocumentChunk], vectors: Sequence[Sequence[float]], signature: str
    ) -> None:
        """Swap the whole content at once; until then the old content stays usable."""
        existing = {collection.name for collection in self.client.list_collections()}
        if _REBUILD_COLLECTION_NAME in existing:
            self.client.delete_collection(_REBUILD_COLLECTION_NAME)
        rebuilt = self._create_collection(_REBUILD_COLLECTION_NAME)
        _write(rebuilt, chunks, vectors)

        with _open_lock:
            if DEFAULT_COLLECTION_NAME in existing:
                self.client.delete_collection(DEFAULT_COLLECTION_NAME)
            rebuilt.modify(name=DEFAULT_COLLECTION_NAME)
            self._collection = None
        self.search_index.replace_chunks(chunks)
        self.search_index.set_meta(_SIGNATURE_KEY, signature)

    @property
    def signature(self) -> str:
        """The embedding setup of the stored vectors."""
        return self.search_index.get_meta(_SIGNATURE_KEY) or ""

    # -- writing ----------------------------------------------------------------------------

    def add(
        self,
        chunks: Sequence[DocumentChunk],
        embeddings: Sequence[Sequence[float]],
        buckets: Sequence[str] | None = None,
        signature: str | None = None,
    ) -> list[str]:
        """Store chunks with their embeddings; chunks that already exist are skipped."""
        known = self.existing_ids([chunk.id for chunk in chunks])
        names = buckets or [_UNKNOWN_BUCKET] * len(chunks)
        new_chunks: list[DocumentChunk] = []
        new_vectors: list[Sequence[float]] = []
        for chunk, vector, bucket in zip(chunks, embeddings, names, strict=True):
            if chunk.id in known:
                continue
            known.add(chunk.id)
            new_chunks.append(chunk.model_copy(update={"bucket": bucket}))
            new_vectors.append(vector)

        if new_chunks:
            # The keyword index comes first: if Kessel is closed in between, the next import
            # completes both, because only the collection decides what is already stored.
            self.search_index.add(new_chunks)
            _write(self.collection, new_chunks, new_vectors)
            if signature is not None:
                self.search_index.set_meta(_SIGNATURE_KEY, signature)
        return [chunk.id for chunk in new_chunks]

    def delete_ids(self, ids: Sequence[str]) -> None:
        """Delete individual chunks."""
        if ids:
            self.collection.delete(ids=list(ids))
            self.search_index.delete(ids)

    def delete_source(self, source: str) -> None:
        """Delete all chunks of a source."""
        self.collection.delete(where={"source": source})
        self.search_index.delete_source(source)

    def rename_bucket(self, old_name: str, new_name: str) -> None:
        """Rename a topic on all of its chunks."""
        results: Any = self.collection.get(where={"bucket": old_name}, include=["metadatas"])
        pairs = zip(results["ids"], results["metadatas"], strict=True)
        for batch in _batched(pairs):
            self.collection.update(
                ids=[chunk_id for chunk_id, _ in batch],
                metadatas=[{**metadata, "bucket": new_name} for _, metadata in batch],
            )
        self.search_index.rename_bucket(old_name, new_name)
        named = self.named_topics()
        if old_name in named:
            self.set_named_topics(named - {old_name} | {new_name})

    def move_source(self, source: str, bucket: str) -> None:
        """Assign a document to another topic."""
        results: Any = self.collection.get(where={"source": source}, include=["metadatas"])
        pairs = zip(results["ids"], results["metadatas"], strict=True)
        for batch in _batched(pairs):
            self.collection.update(
                ids=[chunk_id for chunk_id, _ in batch],
                metadatas=[{**metadata, "bucket": bucket} for _, metadata in batch],
            )
        self.search_index.move_source(source, bucket)

    def named_topics(self) -> set[str]:
        """Return the topics whose names the user chose."""
        return set(json.loads(self.search_index.get_meta(_NAMED_TOPICS_KEY) or "[]"))

    def set_named_topics(self, names: set[str]) -> None:
        """Remember the topics whose names the user chose."""
        self.search_index.set_meta(_NAMED_TOPICS_KEY, json.dumps(sorted(names)))

    def reset(self) -> None:
        """Delete everything."""
        for collection in self.client.list_collections():
            if collection.name in {DEFAULT_COLLECTION_NAME, _REBUILD_COLLECTION_NAME}:
                self.client.delete_collection(collection.name)
        self._collection = None
        self.search_index.reset()

    # -- reading ----------------------------------------------------------------------------

    def search(
        self,
        query_embedding: Sequence[float],
        top_k: int | None = None,
        filter_source: str | None = None,
        filter_bucket: str | None = None,
    ) -> list[tuple[DocumentChunk, float]]:
        """Return the closest chunks with their cosine similarity."""
        results: Any = self.collection.query(
            query_embeddings=np.asarray([query_embedding], dtype=np.float32),
            n_results=top_k or self.settings.search_top_k,
            where=_where(filter_source, filter_bucket),
            include=["documents", "metadatas", "distances"],
        )
        return [
            (_to_chunk(chunk_id, content, metadata), 1.0 - distance)
            for chunk_id, content, metadata, distance in zip(
                results["ids"][0],
                results["documents"][0],
                results["metadatas"][0],
                results["distances"][0],
                strict=True,
            )
        ]

    def similarities(
        self, ids: Sequence[str], query_embedding: Sequence[float]
    ) -> list[tuple[DocumentChunk, float]]:
        """Load specific chunks together with their cosine similarity to a query."""
        if not ids:
            return []
        results: Any = self.collection.get(
            ids=list(ids), include=["documents", "metadatas", "embeddings"]
        )
        if not results["ids"]:
            return []
        query = normalize(np.asarray(query_embedding, dtype=np.float32))
        scores = normalize(np.asarray(results["embeddings"], dtype=np.float32)) @ query
        return [
            (_to_chunk(chunk_id, content, metadata), float(score))
            for chunk_id, content, metadata, score in zip(
                results["ids"], results["documents"], results["metadatas"], scores, strict=True
            )
        ]

    def export(self) -> tuple[list[DocumentChunk], np.ndarray]:
        """Return everything that is stored, in document order."""
        results: Any = self.collection.get(include=["documents", "metadatas", "embeddings"])
        chunks = [
            _to_chunk(*row)
            for row in zip(results["ids"], results["documents"], results["metadatas"], strict=True)
        ]
        order = sorted(range(len(chunks)), key=lambda i: (chunks[i].source, chunks[i].index))
        vectors = np.asarray(results["embeddings"], dtype=np.float32)
        return [chunks[i] for i in order], vectors[order]

    def iter_vectors(self) -> Iterator[tuple[str, np.ndarray]]:
        """Yield (topic, embedding) for every chunk."""
        results: Any = self.collection.get(include=["metadatas", "embeddings"])
        for metadata, vector in zip(results["metadatas"], results["embeddings"], strict=True):
            yield metadata.get("bucket") or _UNKNOWN_BUCKET, np.asarray(vector, dtype=np.float32)

    def count(self) -> int:
        """Return the number of stored chunks."""
        return self.collection.count()

    def existing_ids(self, ids: Sequence[str]) -> set[str]:
        """Return which of the given IDs are already stored."""
        found: set[str] = set()
        for batch in _batched(dict.fromkeys(ids)):
            found.update(self.collection.get(ids=batch, include=[])["ids"])
        return found

    def source_counts(self) -> dict[str, int]:
        """Return every source with its number of chunks, sorted by name."""
        return dict(sorted(self._count_by("source").items()))

    def sources(self) -> list[SourceInfo]:
        """Return every document with its size, topic and age."""
        results: Any = self.collection.get(include=["metadatas"])
        found: dict[str, SourceInfo] = {}
        for metadata in results["metadatas"]:
            source = str(metadata.get("source") or _UNKNOWN_BUCKET)
            created = str(metadata.get("created_at") or "")
            info = found.get(source)
            if info is None:
                bucket = str(metadata.get("bucket") or _UNKNOWN_BUCKET)
                info = SourceInfo(source=source, chunks=0, bucket=bucket)
                found[source] = info
            info.chunks += 1
            info.created_at = max(info.created_at, created)
        return list(found.values())

    def bucket_counts(self) -> dict[str, int]:
        """Return every topic with its number of chunks, largest first."""
        counts = self._count_by("bucket")
        return dict(sorted(counts.items(), key=lambda item: (-item[1], item[0])))

    def _count_by(self, key: str) -> dict[str, int]:
        results: Any = self.collection.get(include=["metadatas"])
        counts: dict[str, int] = {}
        for metadata in results["metadatas"]:
            name = metadata.get(key) or _UNKNOWN_BUCKET
            counts[name] = counts.get(name, 0) + 1
        return counts

    def list_sources(self) -> list[str]:
        """Return all sources."""
        return list(self.source_counts())

    def get_source_chunks(self, source: str) -> list[DocumentChunk]:
        """Return all chunks of a source in document order."""
        return self._get_chunks(_where(source, None))

    def get_bucket_chunks(self, bucket: str, limit: int | None = None) -> list[DocumentChunk]:
        """Return the chunks of a topic."""
        return self._get_chunks(_where(None, bucket), limit)

    def _get_chunks(
        self, where: dict[str, Any] | None, limit: int | None = None
    ) -> list[DocumentChunk]:
        results: Any = self.collection.get(
            where=where, limit=limit, include=["documents", "metadatas"]
        )
        chunks = [
            _to_chunk(chunk_id, content, metadata)
            for chunk_id, content, metadata in zip(
                results["ids"], results["documents"], results["metadatas"], strict=True
            )
        ]
        return sorted(chunks, key=lambda chunk: (chunk.source, chunk.index))


def normalize(vectors: np.ndarray) -> np.ndarray:
    """Scale vectors to unit length; zero vectors stay zero."""
    norms = np.linalg.norm(vectors, axis=-1, keepdims=True)
    result: np.ndarray = vectors / np.where(norms == 0, 1, norms)
    return result


def _write(
    collection: Collection,
    chunks: Sequence[DocumentChunk],
    vectors: Sequence[Sequence[float]],
) -> None:
    for batch in _batched(zip(chunks, vectors, strict=True)):
        collection.add(
            ids=[chunk.id for chunk, _ in batch],
            documents=[chunk.content for chunk, _ in batch],
            metadatas=[
                {
                    "source": chunk.source,
                    "index": chunk.index,
                    "bucket": chunk.bucket or _UNKNOWN_BUCKET,
                    "created_at": chunk.created_at.isoformat(),
                }
                for chunk, _ in batch
            ],
            embeddings=np.asarray([vector for _, vector in batch], dtype=np.float32),
        )


def _without_redundant_tails(chunks: list[DocumentChunk]) -> list[DocumentChunk]:
    """Drop fragments that only repeat the end of their predecessor.

    Versions before 0.2 stored dozens of such fragments per document.
    """
    if chunks and chunks[0].source.lower().endswith(".csv"):
        return chunks  # One chunk per row: a row may legitimately repeat part of another.
    kept: list[DocumentChunk] = []
    for chunk in chunks:
        if not kept or not kept[-1].content.endswith(chunk.content):
            kept.append(chunk)
    return kept
