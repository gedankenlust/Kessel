"""Tests for the import pipeline and topics."""

import pytest

from kessel.buckets import (
    extract_keywords,
    refine_all_bucket_names,
    slugify,
    topic_map,
    unique_name,
)
from kessel.indexing import Indexer, IndexOutdatedError, rebuild_index
from kessel.ingest import chunk_text, ingest_text
from kessel.store import DocumentStore
from tests.conftest import FakeEmbedder


def _indexer(store: DocumentStore, embedder: FakeEmbedder) -> Indexer:
    return Indexer(store, embedder)  # type: ignore[arg-type]


def test_a_document_gets_one_topic(store: DocumentStore, embedder: FakeEmbedder) -> None:
    text = " ".join(f"Topic{i} alpha{i} beta{i} gamma{i}." for i in range(80))
    chunks = chunk_text(text, source="/a.txt", chunk_size=300)
    assert _indexer(store, embedder).add(chunks) == len(chunks) > 3
    assert len(store.bucket_counts()) == 1


def test_similar_documents_share_a_topic(store: DocumentStore, embedder: FakeEmbedder) -> None:
    indexer = _indexer(store, embedder)
    indexer.add(ingest_text("heat pump maintenance in the cellar"))
    indexer.add(ingest_text("heat pump maintenance in the garden"))
    indexer.add(ingest_text("sourdough bread recipe"))
    assert sorted(store.bucket_counts().values()) == [1, 2]


def test_importing_again_adds_nothing(store: DocumentStore, embedder: FakeEmbedder) -> None:
    indexer = _indexer(store, embedder)
    assert indexer.add(ingest_text("Hello world")) == 1
    assert indexer.add(ingest_text("Hello world")) == 0
    assert store.count() == 1


def test_changed_file_replaces_its_old_sections(
    store: DocumentStore, embedder: FakeEmbedder
) -> None:
    indexer = _indexer(store, embedder)
    indexer.add(ingest_text("The rent is 900 Euro", source="/rent.txt"))
    indexer.add(ingest_text("The rent is 950 Euro", source="/rent.txt"))
    assert [chunk.content for chunk in store.get_source_chunks("/rent.txt")] == [
        "The rent is 950 Euro"
    ]


def test_old_sections_stay_if_embedding_fails(store: DocumentStore, embedder: FakeEmbedder) -> None:
    indexer = _indexer(store, embedder)
    indexer.add(ingest_text("Old", source="/a.txt"))

    def fail(*_: object, **__: object) -> list[list[float]]:
        raise RuntimeError

    embedder.embed_documents = fail  # type: ignore[method-assign]
    with pytest.raises(RuntimeError):
        indexer.add(ingest_text("New", source="/a.txt"))
    assert [chunk.content for chunk in store.get_source_chunks("/a.txt")] == ["Old"]


def test_vectors_of_different_models_never_mix(
    store: DocumentStore, embedder: FakeEmbedder
) -> None:
    _indexer(store, embedder).add(ingest_text("Hello"))
    other = FakeEmbedder("other")
    with pytest.raises(IndexOutdatedError):
        _indexer(store, other)
    assert rebuild_index(store, other) == 1  # type: ignore[arg-type]
    _indexer(store, other).add(ingest_text("World"))


def test_names_keep_umlauts() -> None:
    assert slugify("Küche Müller & Größe") == "küche-müller-größe"
    assert unique_name("a", {"a", "a-2"}) == "a-3"
    assert "python" in extract_keywords("Python is great. Python and Python again.")


def test_refining_renames_topics(
    store: DocumentStore, embedder: FakeEmbedder, monkeypatch: pytest.MonkeyPatch
) -> None:
    _indexer(store, embedder).add(ingest_text("sourdough bread recipe"))
    monkeypatch.setattr("kessel.buckets.ask", lambda *_, **__: "Baking Bread")
    assert list(refine_all_bucket_names(store).values()) == ["baking-bread"]
    assert store.bucket_counts() == {"baking-bread": 1}


@pytest.mark.parametrize("topics", [0, 1, 2, 5])
def test_map_positions_stay_on_the_canvas(
    store: DocumentStore, embedder: FakeEmbedder, topics: int
) -> None:
    for i in range(topics):
        _indexer(store, embedder).add(ingest_text(f"unique{i} words{i} here{i}"))
    points = topic_map(store)
    assert len(points) == topics
    assert all(0 <= point.x <= 1 and 0 <= point.y <= 1 for point in points)
