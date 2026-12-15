"""Tests for the vector store and the keyword index."""

import pytest

from kessel.ingest import chunk_text, ingest_text
from kessel.models import DocumentChunk
from kessel.search import search
from kessel.store import DocumentStore
from tests.conftest import FakeEmbedder


def _add(store: DocumentStore, text: str, source: str, bucket: str) -> list[DocumentChunk]:
    chunks = ingest_text(text, source=source)
    embedder = FakeEmbedder()
    vectors = embedder.embed_documents([chunk.content for chunk in chunks])
    store.add(chunks, vectors, buckets=[bucket] * len(chunks), signature=embedder.signature)
    return chunks


@pytest.fixture
def filled(store: DocumentStore) -> DocumentStore:
    _add(store, "Cats are fluffy animals.", "/a.txt", "pets")
    _add(store, "Dogs bark at the mailman.", "/b.txt", "pets")
    _add(store, "The deposit is 2400 Euro.", "/c.txt", "home")
    return store


def test_counts(filled: DocumentStore) -> None:
    assert filled.count() == 3
    assert filled.bucket_counts() == {"pets": 2, "home": 1}
    assert filled.source_counts() == {"/a.txt": 1, "/b.txt": 1, "/c.txt": 1}


def test_filter_by_source_and_topic_together(filled: DocumentStore) -> None:
    query = FakeEmbedder().embed_query("animals")
    results = filled.search(query, filter_source="/a.txt", filter_bucket="pets")
    assert [chunk.source for chunk, _ in results] == ["/a.txt"]


def test_topic_filter_reaches_the_keyword_index(filled: DocumentStore) -> None:
    assert len(filled.search_index.search("fluffy", filter_bucket="pets")) == 1
    assert filled.search_index.search("fluffy", filter_bucket="home") == {}
    filled.rename_bucket("pets", "animals")
    assert len(filled.search_index.search("fluffy", filter_bucket="animals")) == 1
    assert filled.bucket_counts() == {"animals": 2, "home": 1}


def test_natural_questions_find_keywords(filled: DocumentStore) -> None:
    assert len(filled.search_index.search("How much was the deposit for the flat?")) == 1


@pytest.mark.parametrize("query", ['"deposit', "deposit AND (", "a* OR NOT", "'; DROP TABLE", "—"])
def test_special_characters_never_break_a_search(filled: DocumentStore, query: str) -> None:
    search(query, store=filled, embedder=FakeEmbedder())  # type: ignore[arg-type]


def test_best_match_comes_first(filled: DocumentStore) -> None:
    results = search(
        "How high is the deposit?",
        store=filled,
        embedder=FakeEmbedder(),  # type: ignore[arg-type]
    )
    assert results[0].chunk.source == "/c.txt"
    assert [r.score for r in results] == sorted((r.score for r in results), reverse=True)
    assert all(0 <= r.score <= 1 for r in results)


def test_unrelated_content_is_not_listed(filled: DocumentStore) -> None:
    results = search("xylophone", store=filled, embedder=FakeEmbedder())  # type: ignore[arg-type]
    assert results == []


def test_deleting_removes_both_indexes(filled: DocumentStore) -> None:
    filled.delete_source("/a.txt")
    assert filled.count() == 2
    assert filled.search_index.search("fluffy") == {}
    filled.reset()
    assert filled.count() == 0
    assert filled.search_index.search("deposit") == {}


def test_rebuild_switches_the_embedding_model(filled: DocumentStore) -> None:
    assert not filled.needs_rebuild("fake|1")
    assert filled.needs_rebuild("other|1")
    count = filled.rebuild(
        embed=lambda texts: [[1.0, 0.0, float(len(text))] for text in texts],
        signature="other|1",
        assign=lambda chunks, _vectors: [chunk.bucket or "x" for chunk in chunks],
    )
    assert count == filled.count() == 3
    assert not filled.needs_rebuild("other|1")
    assert len(filled.search([1.0, 0.0, 20.0])) == 3
    assert len(filled.search_index.search("deposit")) == 1


def test_failed_rebuild_keeps_the_old_index(filled: DocumentStore) -> None:
    def fail(_texts: object) -> list[list[float]]:
        raise RuntimeError("Ollama stopped")

    with pytest.raises(RuntimeError):
        filled.rebuild(embed=fail, signature="other|1", assign=lambda c, _v: ["x"] * len(c))
    assert DocumentStore().count() == 3
    assert filled.needs_rebuild("other|1")


def test_rebuild_removes_fragments_of_old_versions(store: DocumentStore) -> None:
    text = " ".join(f"Sentence {i} about heating." for i in range(40))
    good = chunk_text(text, source="/old.txt", chunk_size=500, chunk_overlap=50)
    tail = good[-1].content
    junk = [
        DocumentChunk(id=f"junk{i}", source="/old.txt", index=len(good) + i, content=tail[i + 5 :])
        for i in range(10)
    ]
    chunks = [*good, *junk]
    embedder = FakeEmbedder()
    store.add(
        chunks,
        embedder.embed_documents([chunk.content for chunk in chunks]),
        buckets=["x"] * len(chunks),
        signature="old|1",
    )
    store.rebuild(embedder.embed_documents, embedder.signature, lambda c, _v: ["x"] * len(c))
    assert store.count() == len(good)
