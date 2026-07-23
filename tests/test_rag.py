"""Regression tests for strict source grounding."""

import json
from unittest.mock import MagicMock, patch

from kessel.config import Settings
from kessel.evidence import is_inventory_response, parse_evidence, parse_no_evidence_question
from kessel.models import DocumentChunk, SearchResult
from kessel.rag import chat_stream, is_inventory_query


def _result() -> SearchResult:
    return SearchResult(
        chunk=DocumentChunk(
            id="seneca-1",
            source="/documents/seneca.pdf",
            content="Seneca explains that people waste much of their limited lifetime.",
            index=0,
        ),
        distance=0.2,
        score=0.8,
    )


def _response(payload: dict[str, object]) -> dict[str, dict[str, str]]:
    return {"message": {"content": json.dumps(payload)}}


def test_verified_answer_contains_only_cited_evidence(tmp_path: object) -> None:
    client = MagicMock()
    client.chat.side_effect = [
        _response(
            {
                "answer": "Seneca says people waste part of their lifetime. [K1]",
                "citations": ["K1"],
            }
        ),
        _response({"supported": True, "citations": ["K1"]}),
    ]
    settings = Settings(data_dir=tmp_path / "data")  # type: ignore[operator]

    with (
        patch("kessel.rag.get_settings", return_value=settings),
        patch("kessel.rag.search", return_value=[_result()]),
        patch("kessel.rag.ollama.Client", return_value=client),
        patch("kessel.rag.get_messages", return_value=[]),
        patch("kessel.rag.add_message"),
    ):
        streamer = chat_stream("What does Seneca say?", store=MagicMock(), embedder=MagicMock())
        visible = "".join(streamer)

    assert visible == "Seneca says people waste part of their lifetime. [K1]"
    assert parse_evidence(streamer.full_answer)[0].source.endswith("seneca.pdf")
    assert streamer.sources == ["/documents/seneca.pdf"]


def test_unrelated_model_knowledge_is_rejected(tmp_path: object) -> None:
    client = MagicMock()
    client.chat.side_effect = [
        _response(
            {
                "answer": "Michael Jackson was an American singer. [K1]",
                "citations": ["K1"],
            }
        ),
        _response({"supported": False, "citations": []}),
    ]
    settings = Settings(data_dir=tmp_path / "data")  # type: ignore[operator]

    with (
        patch("kessel.rag.get_settings", return_value=settings),
        patch("kessel.rag.search", return_value=[_result()]),
        patch("kessel.rag.ollama.Client", return_value=client),
        patch("kessel.rag.get_messages", return_value=[]),
        patch("kessel.rag.add_message"),
    ):
        streamer = chat_stream("Kennst du Michael Jackson?", store=MagicMock(), embedder=MagicMock())
        visible = "".join(streamer)

    assert "Michael Jackson was" not in visible
    assert parse_evidence(streamer.full_answer) == []
    assert parse_no_evidence_question(streamer.full_answer) == "Kennst du Michael Jackson?"


def test_invalid_or_missing_citation_is_rejected(tmp_path: object) -> None:
    client = MagicMock()
    client.chat.return_value = _response(
        {"answer": "An answer without an inline source.", "citations": ["K1"]}
    )
    settings = Settings(data_dir=tmp_path / "data")  # type: ignore[operator]

    with (
        patch("kessel.rag.get_settings", return_value=settings),
        patch("kessel.rag.search", return_value=[_result()]),
        patch("kessel.rag.ollama.Client", return_value=client),
        patch("kessel.rag.get_messages", return_value=[]),
        patch("kessel.rag.add_message"),
    ):
        streamer = chat_stream("Question", store=MagicMock(), embedder=MagicMock())
        list(streamer)

    assert parse_evidence(streamer.full_answer) == []
    assert client.chat.call_count == 1


def test_inventory_query_is_direct_and_never_calls_search_or_model() -> None:
    store = MagicMock()
    store.list_sources.return_value = [
        "/documents/seneca.pdf",
        "https://example.com/article",
    ]
    store.count_source.side_effect = [12, 3]
    store.bucket_counts.return_value = {"Philosophie": 12, "unknown": 3}
    embedder = MagicMock()

    with (
        patch("kessel.rag.search") as search_mock,
        patch("kessel.rag.ollama.Client") as client_mock,
        patch("kessel.rag.get_settings") as settings_mock,
        patch("kessel.rag.add_message"),
    ):
        streamer = chat_stream(
            "Was hast du alles im Kessel?",
            store=store,
            embedder=embedder,
        )
        visible = "".join(streamer)

    assert "seneca.pdf" in visible
    assert "article" in visible
    assert "/documents/" not in visible
    assert "15" in visible
    assert "Philosophie" in visible
    assert is_inventory_response(streamer.full_answer)
    search_mock.assert_not_called()
    client_mock.assert_not_called()
    settings_mock.assert_not_called()
    embedder.embed.assert_not_called()


def test_inventory_commands_and_common_phrasings_are_recognized() -> None:
    for question in (
        "/bestand",
        "/inventory",
        "Was ist in meinem Kessel?",
        "Welche Dokumente habe ich?",
        "Was habe ich gespeichert?",
        "Show my library",
        "Which files do I have?",
    ):
        assert is_inventory_query(question), question


def test_content_question_is_not_misclassified_as_inventory() -> None:
    assert not is_inventory_query("Was hast du über Michael Jackson im Kessel?")
