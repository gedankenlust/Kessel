"""Hybrid search: vector similarity refined by keyword matches."""

from __future__ import annotations

from kessel.embeddings import EmbeddingClient
from kessel.indexing import require_current_index
from kessel.models import SearchResult
from kessel.store import DocumentStore

_SEMANTIC_WEIGHT = 0.7
_CANDIDATE_FACTOR = 3


def search(
    query: str,
    store: DocumentStore | None = None,
    embedder: EmbeddingClient | None = None,
    top_k: int | None = None,
    filter_source: str | None = None,
    filter_bucket: str | None = None,
) -> list[SearchResult]:
    """Return related chunks, ranked by a weighted fusion score."""
    store = store or DocumentStore()
    embedder = embedder or EmbeddingClient()
    top_k = top_k or store.settings.search_top_k
    if store.count() == 0:
        return []
    require_current_index(store, embedder)

    query_vector = embedder.embed_query(query)
    keyword = store.search_index.search(
        query,
        top_k=top_k * _CANDIDATE_FACTOR,
        filter_source=filter_source,
        filter_bucket=filter_bucket,
    )
    candidates = store.search(
        query_vector,
        top_k=top_k * _CANDIDATE_FACTOR,
        filter_source=filter_source,
        filter_bucket=filter_bucket,
    )
    found = {chunk.id for chunk, _ in candidates}
    candidates += store.similarities([id_ for id_ in keyword if id_ not in found], query_vector)

    results = [
        SearchResult(
            chunk=chunk,
            score=_SEMANTIC_WEIGHT * embedder.profile.relevance(similarity)
            + (1 - _SEMANTIC_WEIGHT) * keyword.get(chunk.id, 0.0),
        )
        for chunk, similarity in candidates
    ]
    related = [result for result in results if result.score > 0]
    return sorted(related, key=lambda result: result.score, reverse=True)[:top_k]
