"""Embeddings via Ollama."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

import ollama

from kessel.config import get_settings
from kessel.evidence import source_title
from kessel.i18n import t
from kessel.models import DocumentChunk

# Bump when the way texts are embedded changes, so existing indexes get rebuilt.
_EMBEDDING_FORMAT = 3
_BATCH_SIZE = 32


class EmbeddingError(Exception):
    """Raised when embeddings cannot be generated."""


@dataclass(frozen=True)
class EmbeddingProfile:
    """How a model family expects its input and how close related texts score."""

    query_prefix: str = ""
    # The title tells similar documents apart, such as the contracts of two flats.
    document_format: str = "{title}\n{text}"
    topic_similarity: float = 0.6
    # Cosine similarity of unrelated and of clearly matching texts. Every model has its own
    # range, so raw values say little about relevance.
    relevance_range: tuple[float, float] = (0.0, 0.8)

    def relevance(self, similarity: float) -> float:
        """Map a cosine similarity to a relevance from 0 to 1."""
        low, high = self.relevance_range
        return min(1.0, max(0.0, (similarity - low) / (high - low)))


_PROFILES = {
    "embeddinggemma": EmbeddingProfile(
        query_prefix="task: search result | query: ",
        document_format="title: {title} | text: {text}",
        topic_similarity=0.45,
        relevance_range=(0.1, 0.55),
    ),
    "bge-m3": EmbeddingProfile(topic_similarity=0.52, relevance_range=(0.33, 0.7)),
    "nomic-embed-text": EmbeddingProfile(
        query_prefix="search_query: ",
        document_format="search_document: {title}\n{text}",
        topic_similarity=0.72,
        relevance_range=(0.3, 0.8),
    ),
}


class EmbeddingClient:
    """Client for Ollama embeddings."""

    def __init__(self, base_url: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self.base_url = base_url or settings.ollama_url
        self.model = model or settings.embedding_model
        self.profile = _PROFILES.get(self.model.split(":")[0], EmbeddingProfile())
        self._client: ollama.Client | None = None

    @property
    def client(self) -> ollama.Client:
        """The lazily created Ollama client."""
        if self._client is None:
            self._client = ollama.Client(host=self.base_url)
        return self._client

    @property
    def signature(self) -> str:
        """Identify the vector space; vectors with different signatures never mix."""
        return f"{self.model.removesuffix(':latest')}|{_EMBEDDING_FORMAT}"

    def _embed(self, texts: Sequence[str], retries: int) -> list[list[float]]:
        for attempt in range(retries + 1):
            try:
                response = self.client.embed(model=self.model, input=list(texts))
                return [list(vector) for vector in response.embeddings]
            except Exception as exc:
                missing_model = isinstance(exc, ollama.ResponseError) and exc.status_code == 404
                if attempt == retries or missing_model:
                    raise EmbeddingError(
                        t("error.embedding", model=self.model, url=self.base_url, error=exc)
                    ) from exc
                time.sleep(0.5 * (attempt + 1))
        raise AssertionError("unreachable")

    def embed_query(self, text: str, retries: int = 2) -> list[float]:
        """Embed a search query."""
        return self._embed([self.profile.query_prefix + text], retries)[0]

    def embed_documents(
        self,
        chunks: Sequence[DocumentChunk],
        retries: int = 2,
        progress: Callable[[int, int], None] | None = None,
    ) -> list[list[float]]:
        """Embed stored sections together with the title of their document."""
        texts = [
            self.profile.document_format.format(
                title=source_title(chunk.source) or "none", text=chunk.content
            )
            for chunk in chunks
        ]
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _BATCH_SIZE):
            vectors.extend(self._embed(texts[start : start + _BATCH_SIZE], retries))
            if progress is not None:
                progress(len(vectors), len(texts))
        return vectors

    def health_check(self) -> bool:
        """Return whether Ollama is reachable."""
        try:
            self.client.list()
            return True
        except Exception:
            return False
