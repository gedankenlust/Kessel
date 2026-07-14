"""Hybrid search over Kessel: vector similarity + FTS5 keyword search."""

from __future__ import annotations

from typing import Any

from kessel.embeddings import EmbeddingClient
from kessel.models import DocumentChunk, SearchResult
from kessel.store import DocumentStore


def _normalize_semantic(distance: float) -> float:
    """Convert cosine distance to a [0, 1] score (higher is better)."""
    # Cosine distance ranges from 0 (identical) to 2 (opposite).
    return max(0.0, 1.0 - distance / 2.0)


def _normalize_keyword(rank: float) -> float:
    """Convert FTS5 rank to a [0, 1] score.

    FTS5 rank is negative; values closer to zero mean higher relevance.
    """
    # A rank of 0 is a perfect match; -1000 is very weak.
    return max(0.0, min(1.0, 1.0 + rank / 1000.0))


def _lexical_score(query: str, content: str) -> float:
    """Simple lexical re-ranking bonus based on term overlap and exact phrase."""
    query_lower = query.lower()
    content_lower = content.lower()
    query_terms = [term for term in query_lower.split() if term]
    if not query_terms:
        return 0.0

    term_hits = sum(1 for term in query_terms if term in content_lower)
    overlap = term_hits / len(query_terms)

    phrase_bonus = 0.3 if query_lower in content_lower else 0.0
    return min(1.0, overlap + phrase_bonus)


def search(
    query: str,
    store: DocumentStore | None = None,
    embedder: EmbeddingClient | None = None,
    top_k: int | None = None,
    filter_source: str | None = None,
    filter_bucket: str | None = None,
    semantic_weight: float = 0.7,
) -> list[SearchResult]:
    """Run a hybrid search over stored chunks.

    Combines vector similarity with full-text keyword search and returns the
    top-k results ranked by a weighted fusion score.
    """
    store = store or DocumentStore()
    embedder = embedder or EmbeddingClient()
    settings = store.settings
    top_k = top_k or settings.search_top_k

    # Semantic search
    query_embedding = embedder.embed(query)
    raw_vector = store.search(
        query_embedding=query_embedding,
        top_k=top_k * 3,
        filter_source=filter_source,
        filter_bucket=filter_bucket,
    )

    # Keyword search
    raw_keyword = store.search_index.search(
        query=query,
        top_k=top_k * 3,
        filter_source=filter_source,
        filter_bucket=filter_bucket,
    )

    # Fuse scores
    fused: dict[str, dict[str, Any]] = {}
    for r in raw_vector:
        fused[r["id"]] = {
            "id": r["id"],
            "content": r["content"],
            "metadata": r["metadata"],
            "semantic": _normalize_semantic(r["distance"]),
            "keyword": 0.0,
        }

    for r in raw_keyword:
        chunk_id = r["id"]
        if chunk_id in fused:
            fused[chunk_id]["keyword"] = _normalize_keyword(r["rank"])
        else:
            fused[chunk_id] = {
                "id": chunk_id,
                "content": r["content"],
                "metadata": {
                    "source": r["source"],
                    "index": -1,
                    "bucket": r.get("bucket"),
                },
                "semantic": 0.0,
                "keyword": _normalize_keyword(r["rank"]),
            }

    for item in fused.values():
        hybrid = semantic_weight * item["semantic"] + (1 - semantic_weight) * item["keyword"]
        lexical = _lexical_score(query, item["content"])
        item["score"] = 0.8 * hybrid + 0.2 * lexical

    sorted_results = sorted(fused.values(), key=lambda x: x["score"], reverse=True)[:top_k]

    return [
        SearchResult(
            chunk=DocumentChunk(
                id=r["id"],
                source=r["metadata"]["source"],
                content=r["content"],
                index=int(r["metadata"].get("index", -1)),
                bucket=r["metadata"].get("bucket"),
            ),
            distance=1.0 - r["score"],
            score=r["score"],
        )
        for r in sorted_results
    ]
