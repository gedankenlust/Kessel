"""Tests for deterministic quote and passage retrieval."""

from unittest.mock import MagicMock, patch

from kessel.direct_lookup import direct_lookup
from kessel.evidence import parse_evidence
from kessel.models import DocumentChunk
from kessel.rag import _is_list_query, chat_stream


def _seneca_chunks() -> list[DocumentChunk]:
    source = "/documents/seneca.pdf"
    return [
        DocumentChunk(
            id="seneca-0",
            source=source,
            index=0,
            content=(
                "3. Mögen auch die glänzenden Geister aller Zeiten über diese Tatsache in "
                "Übereinstimmung sein, so werden sie sich doch niemals genug wundern können "
                "über diese geistige Finsternis der Menschen."
            ),
        ),
        DocumentChunk(
            id="seneca-1",
            source=source,
            index=1,
            content=(
                "über diese geistige Finsternis der Menschen. Denn niemand gestattet, dass "
                "sein Land besetzt wird, aber das eigene Leben überlässt man vielen."
            ),
        ),
    ]


def _store() -> MagicMock:
    store = MagicMock()
    store.list_sources.return_value = ["/documents/seneca.pdf"]
    store.get_source_chunks.return_value = _seneca_chunks()
    return store


def test_exact_quote_continuation_is_copied_without_model() -> None:
    result = direct_lookup(
        "Mögen auch die glänzenden Geister aller Zeiten .....wie geht es weiter?",
        _store(),
    )

    assert result.handled
    assert result.result is not None
    assert "Übereinstimmung" in result.result.answer
    assert "Finsternis" in result.result.answer
    assert "/documents/" not in result.result.answer
    assert result.result.evidence[0].chunk_id == "seneca-0"


def test_explicit_topic_lookup_returns_literal_passage() -> None:
    result = direct_lookup("Was steht über Geister im Kessel?", _store())

    assert result.handled
    assert result.result is not None
    assert "glänzenden Geister" in result.result.answer
    assert "[K1]" in result.result.answer


def test_direct_query_without_literal_match_is_handled_as_no_match() -> None:
    result = direct_lookup("Was steht über Michael Jackson im Kessel?", _store())

    assert result.handled
    assert result.result is None


def test_quote_route_never_calls_embedding_search_or_ollama() -> None:
    embedder = MagicMock()
    with (
        patch("kessel.rag.get_settings") as settings_mock,
        patch("kessel.rag.search") as search_mock,
        patch("kessel.rag.ollama.Client") as client_mock,
        patch("kessel.rag.add_message"),
    ):
        streamer = chat_stream(
            "Mögen auch die glänzenden Geister aller Zeiten ... wie geht es weiter?",
            store=_store(),
            embedder=embedder,
        )
        visible = "".join(streamer)

    assert "Übereinstimmung" in visible
    assert parse_evidence(streamer.full_answer)
    settings_mock.assert_not_called()
    search_mock.assert_not_called()
    client_mock.assert_not_called()
    embedder.embed.assert_not_called()


def test_all_times_is_not_misread_as_list_request() -> None:
    assert not _is_list_query("Mögen die Geister aller Zeiten übereinstimmen")
    assert _is_list_query("Liste alle Gedanken auf")
