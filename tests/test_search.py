"""Tests für die semantische Suche."""

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from kessel.config import Settings, reset_settings
from kessel.embeddings import EmbeddingClient
from kessel.ingest import ingest_text
from kessel.search import search
from kessel.store import DocumentStore


@pytest.fixture
def temp_env(tmp_path: Path) -> tuple[DocumentStore, EmbeddingClient]:
    reset_settings()
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    store = DocumentStore(settings=settings)

    embedder = MagicMock(spec=EmbeddingClient)
    embedder.embed.return_value = [1.0, 0.0] + [0.0] * 766

    chunks = ingest_text("Katzen sind flauschig.", source="a")
    store.add(chunks, [[1.0, 0.0] + [0.0] * 766])

    return store, embedder


def test_search_returns_results(temp_env: tuple[DocumentStore, EmbeddingClient]) -> None:
    store, embedder = temp_env
    results = search("Katzen", store=store, embedder=embedder)
    assert len(results) == 1
    assert "Katzen" in results[0].chunk.content
