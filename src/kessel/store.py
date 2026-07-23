"""ChromaDB-basierter Speicher für Chunks und Embeddings."""

from __future__ import annotations

import hashlib
from typing import Any

import chromadb
from chromadb.api.models.Collection import Collection

from kessel.config import Settings, get_settings
from kessel.models import DocumentChunk
from kessel.search_index import SearchIndex

DEFAULT_COLLECTION_NAME = "kessel"


class DocumentStore:
    """Wrapper um ChromaDB für Kessel-Dokumente."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._client: Any | None = None
        self._collection: Collection | None = None
        self._search_index: SearchIndex | None = None

    @property
    def search_index(self) -> SearchIndex:
        if self._search_index is None:
            self._search_index = SearchIndex(self.settings)
        return self._search_index

    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = chromadb.PersistentClient(path=str(self.settings.chroma_dir))
        return self._client

    @property
    def collection(self) -> Collection:
        if self._collection is None:
            self._collection = self.client.get_or_create_collection(
                name=DEFAULT_COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
        return self._collection

    def _hash_chunk(self, chunk: DocumentChunk) -> str:
        """Erzeugt einen Hash für die Duplikatserkennung."""
        return hashlib.sha256(chunk.compute_hash().encode()).hexdigest()[:16]

    def add(
        self,
        chunks: list[DocumentChunk],
        embeddings: list[list[float]],
        buckets: list[str] | None = None,
    ) -> list[str]:
        """Fügt Chunks mit Embeddings zur Datenbank hinzu.

        Doppelte Einträge anhand von Quelle + Index + Inhalt werden übersprungen.
        """
        if not chunks:
            return []

        ids: list[str] = []
        documents: list[str] = []
        metadatas: list[dict[str, Any]] = []
        embedding_list: list[list[float]] = []
        added_chunks: list[DocumentChunk] = []

        existing = self.collection.get()
        existing_ids = set(existing.get("ids", []))

        bucket_list = buckets or ["unbekannt"] * len(chunks)

        for chunk, embedding, bucket in zip(chunks, embeddings, bucket_list, strict=False):
            chunk_hash = self._hash_chunk(chunk)
            doc_id = chunk.id
            if doc_id in existing_ids:
                continue

            ids.append(doc_id)
            documents.append(chunk.content)
            metadatas.append(
                {
                    "source": chunk.source,
                    "index": chunk.index,
                    "hash": chunk_hash,
                    "bucket": bucket,
                    "created_at": chunk.created_at.isoformat(),
                }
            )
            embedding_list.append(embedding)
            added_chunks.append(chunk)

        if ids:
            self.collection.add(
                ids=ids,
                documents=documents,
                metadatas=metadatas,  # type: ignore[arg-type]
                embeddings=embedding_list,  # type: ignore[arg-type]
            )
            self.search_index.add(added_chunks)

        return ids

    def search(
        self,
        query_embedding: list[float],
        top_k: int | None = None,
        filter_source: str | None = None,
        filter_bucket: str | None = None,
    ) -> list[dict[str, Any]]:
        """Semantische Suche über gespeicherte Chunks."""
        top_k = top_k or self.settings.search_top_k
        where_parts: dict[str, str] = {}
        if filter_source:
            where_parts["source"] = filter_source
        if filter_bucket:
            where_parts["bucket"] = filter_bucket
        where: dict[str, str] | None = where_parts or None

        results: Any = self.collection.query(
            query_embeddings=[query_embedding],  # type: ignore[arg-type]
            n_results=top_k,
            where=where,  # type: ignore[arg-type]
            include=["documents", "metadatas", "distances"],
        )

        formatted: list[dict[str, Any]] = []
        result_ids: list[str] = results.get("ids", [[]])[0]
        result_documents: list[str] = results.get("documents", [[]])[0]
        result_metadatas: list[dict[str, Any]] = results.get("metadatas", [[]])[0]
        result_distances: list[float] = results.get("distances", [[]])[0]

        for i in range(len(result_ids)):
            formatted.append(
                {
                    "id": result_ids[i],
                    "content": result_documents[i],
                    "metadata": result_metadatas[i],
                    "distance": result_distances[i],
                }
            )
        return formatted

    def count(self) -> int:
        """Anzahl der gespeicherten Chunks."""
        return self.collection.count()

    def delete_source(self, source: str) -> None:
        """Löscht alle Chunks einer Quelle."""
        self.collection.delete(where={"source": source})
        self.search_index.delete_source(source)

    def list_sources(self) -> list[str]:
        """Gibt alle eindeutigen Quellen zurück."""
        results: Any = self.collection.get(include=["metadatas"])
        sources = {meta.get("source", "unknown") for meta in results.get("metadatas", [])}
        return sorted(sources)

    def count_source(self, source: str) -> int:
        """Gibt die Anzahl der Chunks einer Quelle zurück."""
        results: Any = self.collection.get(where={"source": source}, include=[])
        return len(results.get("ids", []))

    def bucket_counts(self) -> dict[str, int]:
        """Returns the number of chunks per bucket."""
        results: Any = self.collection.get(include=["metadatas"])
        counts: dict[str, int] = {}
        for meta in results.get("metadatas", []):
            bucket = meta.get("bucket") or "unknown"
            counts[bucket] = counts.get(bucket, 0) + 1
        return counts

    def get_source_chunks(self, source: str) -> list[DocumentChunk]:
        """Gibt alle Chunks einer Quelle zurück."""
        results: Any = self.collection.get(
            where={"source": source},
            include=["documents", "metadatas"],
        )
        chunks: list[DocumentChunk] = []
        ids = results.get("ids", [])
        documents = results.get("documents", [])
        metadatas = results.get("metadatas", [])
        for i in range(len(ids)):
            meta = metadatas[i] if i < len(metadatas) else {}
            chunks.append(
                DocumentChunk(
                    id=ids[i],
                    source=source,
                    content=documents[i],
                    index=int(meta.get("index", 0)),
                    bucket=meta.get("bucket"),
                )
            )
        return sorted(chunks, key=lambda chunk: chunk.index)

    def rename_bucket(self, old_name: str, new_name: str) -> None:
        """Benennt alle Chunks eines Buckets um."""
        results: Any = self.collection.get(where={"bucket": old_name}, include=["metadatas"])
        ids = results.get("ids", [])
        metadatas = results.get("metadatas", [])

        updated: list[dict[str, Any]] = []
        for metadata in metadatas:
            new_meta = dict(metadata)
            new_meta["bucket"] = new_name
            updated.append(new_meta)

        if ids:
            self.collection.update(ids=ids, metadatas=updated)  # type: ignore[arg-type]

    def reset(self) -> None:
        """Löscht die komplette Collection (Vorsicht!)."""
        self.client.delete_collection(name=DEFAULT_COLLECTION_NAME)
        self._collection = None
        self.search_index.reset()
