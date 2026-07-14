"""Embeddings über Ollama."""

from __future__ import annotations

import time
from typing import cast

import ollama
from ollama import Client

from kessel.config import get_settings


class EmbeddingError(Exception):
    """Fehler beim Erzeugen von Embeddings."""

    pass


class EmbeddingClient:
    """Client für Ollama-Embeddings."""

    def __init__(self, base_url: str | None = None, model: str | None = None) -> None:
        settings = get_settings()
        self.base_url = base_url or settings.ollama_url
        self.model = model or settings.embedding_model
        self._client: Client | None = None

    @property
    def client(self) -> Client:
        if self._client is None:
            self._client = ollama.Client(host=self.base_url)
        return self._client

    def embed(self, text: str, retries: int = 2) -> list[float]:
        """Erzeugt ein Embedding für einen einzelnen Text."""
        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                response = self.client.embeddings(model=self.model, prompt=text)
                return cast(list[float], response["embedding"])
            except Exception as exc:
                last_error = exc
                if attempt < retries:
                    time.sleep(0.5 * (attempt + 1))

        raise EmbeddingError(
            f"Konnte Embedding für Modell '{self.model}' nicht erzeugen. "
            f"Läuft Ollama unter {self.base_url}? Fehler: {last_error}"
        ) from last_error

    def embed_batch(self, texts: list[str], retries: int = 2) -> list[list[float]]:
        """Erzeugt Embeddings für mehrere Texte."""
        return [self.embed(text, retries=retries) for text in texts]

    def health_check(self) -> bool:
        """Prüft, ob Ollama erreichbar ist."""
        try:
            self.client.list()
            return True
        except Exception:
            return False
