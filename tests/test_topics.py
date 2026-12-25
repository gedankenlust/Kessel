"""Tests for topics the user names or fills by hand."""

import pytest

from kessel.buckets import move_source, refine_all_bucket_names, rename_topic, topic_title
from kessel.indexing import Indexer, rebuild_index
from kessel.ingest import ingest_text
from kessel.store import DocumentStore
from tests.conftest import FakeEmbedder


@pytest.fixture
def filled(store: DocumentStore, embedder: FakeEmbedder) -> DocumentStore:
    indexer = Indexer(store, embedder)  # type: ignore[arg-type]
    indexer.add(ingest_text("Tomatoes tomatoes balcony balcony.", source="/a.md"))
    indexer.add(ingest_text("Example Author Example Author lifetime lifetime.", source="/b.md"))
    return store


def _topic(store: DocumentStore, source: str) -> str:
    return next(info.bucket for info in store.sources() if info.source == source)


def test_titles_are_readable() -> None:
    assert topic_title("balkon-pflanzen") == "Balkon Pflanzen"
    assert topic_title("My iPhone-Tricks") == "My iPhone-Tricks"
    assert topic_title("") == ""


def test_chosen_names_survive_refining_and_rebuilding(
    filled: DocumentStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    rename_topic(filled, _topic(filled, "/a.md"), "  My   Garden ")
    monkeypatch.setattr("kessel.buckets.ask", lambda *_, **__: "Something else")
    refine_all_bucket_names(filled)
    rebuild_index(filled, FakeEmbedder("new"))  # type: ignore[arg-type]
    assert _topic(filled, "/a.md") == "My Garden"
    assert _topic(filled, "/b.md") == "something-else"


def test_renaming_to_an_existing_topic_merges_both(filled: DocumentStore) -> None:
    old, other = _topic(filled, "/a.md"), _topic(filled, "/b.md")
    rename_topic(filled, old, topic_title(other))
    assert filled.bucket_counts() == {other: 2}


def test_unchanged_or_empty_name_changes_nothing(filled: DocumentStore) -> None:
    before = filled.bucket_counts()
    name = next(iter(before))
    for new_name in ("", "  ", topic_title(name)):
        rename_topic(filled, name, new_name)
    assert filled.bucket_counts() == before
    assert filled.named_topics() == set()


def test_document_can_be_moved(filled: DocumentStore) -> None:
    other = _topic(filled, "/b.md")
    move_source(filled, "/a.md", topic_title(other))
    assert filled.bucket_counts() == {other: 2}
    move_source(filled, "/a.md", "Garden")
    assert _topic(filled, "/a.md") == "Garden"
    assert [chunk.source for chunk in filled.get_bucket_chunks("Garden", 5)] == ["/a.md"]
    with pytest.raises(ValueError):
        move_source(filled, "/a.md", " ")
