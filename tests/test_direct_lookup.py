"""Tests for deterministic quote and passage retrieval."""

from unittest.mock import MagicMock, patch

from kessel.direct_lookup import direct_lookup
from kessel.evidence import parse_evidence
from kessel.indexing import Indexer
from kessel.ingest import ingest_text
from kessel.models import DocumentChunk
from kessel.rag import _is_list_query, chat_stream
from kessel.store import DocumentStore
from tests.conftest import FakeEmbedder


def _essay_chunks() -> list[DocumentChunk]:
    source = "/documents/essay.pdf"
    return [
        DocumentChunk(
            id="essay-0",
            source=source,
            index=0,
            content=(
                "3. Wenn auch die freundlichen Geister aller Zeiten im Garten einer Meinung "
                "sind, so streiten sie doch jeden Abend über die roten Tomaten im alten "
                "Schuppen."
            ),
        ),
        DocumentChunk(
            id="essay-1",
            source=source,
            index=1,
            content=(
                "über die roten Tomaten im alten Schuppen. Denn niemand gießt sie, aber "
                "alle Nachbarn bekommen welche."
            ),
        ),
    ]


def _add(store: DocumentStore, embedder: FakeEmbedder, text: str, source: str) -> None:
    Indexer(store, embedder).add(ingest_text(text, source=source))  # type: ignore[arg-type]


def _store() -> MagicMock:
    store = MagicMock()
    store.list_sources.return_value = ["/documents/essay.pdf"]
    store.get_source_chunks.return_value = _essay_chunks()
    return store


def test_exact_quote_continuation_is_copied_without_model() -> None:
    result = direct_lookup(
        "Wenn auch die freundlichen Geister aller Zeiten .....wie geht es weiter?",
        _store(),
    )

    assert result.handled
    assert result.result is not None
    assert "Meinung" in result.result.answer
    assert "Schuppen" in result.result.answer
    assert "/documents/" not in result.result.answer
    assert result.result.evidence[0].chunk_id == "essay-0"


def test_explicit_topic_lookup_returns_literal_passage() -> None:
    result = direct_lookup("Was steht über Geister im Kessel?", _store())

    assert result.handled
    assert result.result is not None
    assert "freundlichen Geister" in result.result.answer
    assert "[K1]" in result.result.answer


def test_topic_without_literal_match_is_left_to_the_search_by_meaning() -> None:
    assert not direct_lookup("Was steht über Michael Jackson im Kessel?", _store()).handled


def test_short_topics_only_match_whole_word_beginnings() -> None:
    # "Eis" is part of "Geister", but the text says nothing about ice cream.
    assert not direct_lookup("Was steht über Eis?", _store()).handled


def test_sections_that_mention_a_topic_most_often_come_first(
    store: DocumentStore, embedder: FakeEmbedder
) -> None:
    for number in range(6):
        _add(store, embedder, f"Note {number} mentions a deposit.", f"/a{number}.txt")
    _add(store, embedder, "Deposit rules: the deposit is paid before the deposit date.", "/z.txt")
    result = direct_lookup("What is written about deposit?", store).result
    assert result is not None
    assert result.evidence[0].source == "/z.txt"
    assert len(result.evidence) == 5


def test_quote_route_never_calls_embedding_search_or_ollama() -> None:
    embedder = MagicMock()
    with (
        patch("kessel.rag.get_settings") as settings_mock,
        patch("kessel.rag.search") as search_mock,
        patch("kessel.rag.ask") as ask_mock,
        patch("kessel.rag.add_message"),
    ):
        streamer = chat_stream(
            "Wenn auch die freundlichen Geister aller Zeiten ... wie geht es weiter?",
            store=_store(),
            embedder=embedder,
        )
        visible = "".join(streamer)

    assert "Meinung" in visible
    assert parse_evidence(streamer.full_answer)
    settings_mock.assert_not_called()
    search_mock.assert_not_called()
    ask_mock.assert_not_called()
    embedder.embed_query.assert_not_called()


def test_all_times_is_not_misread_as_list_request() -> None:
    assert not _is_list_query("Streiten die Geister aller Zeiten")
    assert _is_list_query("Liste alle Gedanken auf")
