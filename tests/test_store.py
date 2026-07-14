"""Tests für den ChromaDB-Store."""

from pathlib import Path

import pytest

from kessel.config import Settings, reset_settings
from kessel.ingest import ingest_text
from kessel.store import DocumentStore


@pytest.fixture
def temp_store(tmp_path: Path) -> DocumentStore:
    reset_settings()
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    return DocumentStore(settings=settings)


def test_add_and_count(temp_store: DocumentStore) -> None:
    chunks = ingest_text("Hallo Welt", source="test")
    embeddings = [[0.1] * 768]
    ids = temp_store.add(chunks, embeddings)
    assert len(ids) == 1
    assert temp_store.count() == 1


def test_duplicate_add_is_skipped(temp_store: DocumentStore) -> None:
    chunks = ingest_text("Einmalig", source="test")
    embeddings = [[0.2] * 768]
    temp_store.add(chunks, embeddings)
    ids = temp_store.add(chunks, embeddings)
    assert len(ids) == 0
    assert temp_store.count() == 1


def test_search(temp_store: DocumentStore) -> None:
    chunks = [
        *ingest_text("Katzen sind flauschig.", source="a"),
        *ingest_text("Hunde bellen laut.", source="b"),
    ]
    embeddings = [
        [1.0, 0.0] + [0.0] * 766,
        [0.0, 1.0] + [0.0] * 766,
    ]
    temp_store.add(chunks, embeddings)

    results = temp_store.search(query_embedding=[0.9, 0.1] + [0.0] * 766, top_k=2)
    assert len(results) == 2
    assert "Katzen" in results[0]["content"]


def test_rename_bucket(temp_store: DocumentStore) -> None:
    chunks = ingest_text("Python ist toll.", source="a")
    temp_store.add(chunks, [[0.5] * 768], buckets=["alt-name"])

    temp_store.rename_bucket("alt-name", "neuer-name")

    all_data = temp_store.collection.get(include=["metadatas"])
    assert all_data["metadatas"][0]["bucket"] == "neuer-name"
