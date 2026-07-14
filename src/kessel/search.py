"""Semantische Suche über den Kessel."""

from kessel.embeddings import EmbeddingClient
from kessel.models import DocumentChunk, SearchResult
from kessel.store import DocumentStore


def search(
    query: str,
    store: DocumentStore | None = None,
    embedder: EmbeddingClient | None = None,
    top_k: int | None = None,
    filter_source: str | None = None,
    filter_bucket: str | None = None,
) -> list[SearchResult]:
    """Führt eine semantische Suche aus."""
    store = store or DocumentStore()
    embedder = embedder or EmbeddingClient()

    query_embedding = embedder.embed(query)
    raw_results = store.search(
        query_embedding=query_embedding,
        top_k=top_k,
        filter_source=filter_source,
        filter_bucket=filter_bucket,
    )

    return [
        SearchResult(
            chunk=DocumentChunk(
                id=r["id"],
                source=r["metadata"]["source"],
                content=r["content"],
                index=int(r["metadata"]["index"]),
                bucket=r["metadata"].get("bucket"),
            ),
            distance=r["distance"],
        )
        for r in raw_results
    ]
