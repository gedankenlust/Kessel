"""Tests for strict source grounding."""

import json
from collections.abc import Callable

import pytest

from kessel import rag
from kessel.chat_history import get_messages
from kessel.evidence import (
    is_general_knowledge,
    is_inventory_response,
    parse_evidence,
    parse_no_evidence_question,
)
from kessel.indexing import Indexer
from kessel.ingest import ingest_text
from kessel.rag import ChatError, ChatStream, chat_stream, general_chat, is_inventory_query
from kessel.store import DocumentStore
from tests.conftest import FakeEmbedder

Replies = Callable[..., list[list[dict[str, str]]]]


@pytest.fixture
def replies(monkeypatch: pytest.MonkeyPatch) -> Replies:
    """Queue model replies; returns the list of prompts the model received."""

    def queue(*answers: str | bool) -> list[list[dict[str, str]]]:
        remaining = list(answers)
        prompts: list[list[dict[str, str]]] = []

        def ask(_model: str, messages: list[dict[str, str]], **_: object) -> str:
            prompts.append(messages)
            answer = remaining.pop(0)
            return json.dumps({"supported": answer}) if isinstance(answer, bool) else answer

        monkeypatch.setattr(rag, "ask", ask)
        return prompts

    return queue


@pytest.fixture
def filled(store: DocumentStore, embedder: FakeEmbedder) -> DocumentStore:
    indexer = Indexer(store, embedder)  # type: ignore[arg-type]
    indexer.add(
        ingest_text("Example Author says people waste their lifetime.", source="/docs/essay.pdf")
    )
    indexer.add(ingest_text("The deposit is 2400 Euro.", source="/docs/rent.md"))
    return store


def _ask(question: str, store: DocumentStore) -> tuple[str, ChatStream]:
    stream = chat_stream(question, store=store, embedder=FakeEmbedder())  # type: ignore[arg-type]
    return "".join(stream), stream


def test_verified_answer_lists_only_cited_sources(filled: DocumentStore, replies: Replies) -> None:
    replies("The deposit is 2400 Euro [K1].", True)
    visible, stream = _ask("How high is the deposit?", filled)
    assert visible == "The deposit is 2400 Euro [K1]."
    assert stream.sources == ["/docs/rent.md"]
    assert [ref.source for ref in parse_evidence(stream.full_answer)] == ["/docs/rent.md"]


def test_citations_are_renumbered_to_match_the_list(
    filled: DocumentStore, replies: Replies
) -> None:
    replies("People waste time [K2].", True)
    visible, stream = _ask("How high is the deposit?", filled)
    assert visible == "People waste time [K1]."
    assert stream.sources == ["/docs/essay.pdf"]


def test_grouped_citations_are_understood(filled: DocumentStore, replies: Replies) -> None:
    replies("Both [K1, K2].", True)
    visible, stream = _ask("How high is the deposit?", filled)
    assert visible == "Both [K1] [K2]."
    assert len(stream.evidence) == 2


def test_quotes_in_an_answer_are_kept(filled: DocumentStore, replies: Replies) -> None:
    replies('He calls it "waste" of time [K1].', True)
    assert '"waste" of time' in _ask("What does Example Author say about lifetime?", filled)[0]


def test_unsupported_model_knowledge_is_rejected(filled: DocumentStore, replies: Replies) -> None:
    replies("Michael Jackson was a singer [K1].", False)
    visible, stream = _ask("Do you know Michael Jackson?", filled)
    assert "singer" not in visible
    assert parse_evidence(stream.full_answer) == []
    assert parse_no_evidence_question(stream.full_answer) == "Do you know Michael Jackson?"


@pytest.mark.parametrize("answer", ["No citation at all.", "Invented source [K9]."])
def test_missing_or_invented_citations_are_rejected(
    filled: DocumentStore, replies: Replies, answer: str
) -> None:
    prompts = replies(answer)
    visible, stream = _ask("How high is the deposit?", filled)
    assert answer not in visible
    assert parse_evidence(stream.full_answer) == []
    assert len(prompts) == 1


def test_model_without_an_answer_offers_general_knowledge(
    filled: DocumentStore, replies: Replies
) -> None:
    replies("NO_ANSWER")
    _, stream = _ask("How high is the deposit in Rome?", filled)
    assert parse_no_evidence_question(stream.full_answer) == "How high is the deposit in Rome?"


def test_general_knowledge_is_marked(replies: Replies) -> None:
    replies("Rome is in Italy.")
    assert is_general_knowledge(general_chat("Where is Rome?"))


def test_latest_messages_reach_the_model_without_markers(
    filled: DocumentStore, replies: Replies
) -> None:
    for number in range(12):
        question = f"How high is the deposit, try {number}?"
        replies(*[question][: number > 0], f"Answer {number} [K1].", True)
        _ask(question, filled)
    prompts = replies("How high is the deposit?", "Last [K1].", True)
    _ask("How high is the deposit?", filled)
    history = [message["content"] for message in prompts[1][1:-1]]
    assert len(history) == 10
    assert history[-1].startswith("Answer 11")
    assert not any("[K1]" in text or "kessel" in text for text in history)


def test_follow_up_questions_are_completed_before_the_search(
    filled: DocumentStore, replies: Replies
) -> None:
    indexer = Indexer(filled, FakeEmbedder())  # type: ignore[arg-type]
    for number in range(15):
        indexer.add(ingest_text(f"What does it cost? Item {number}.", source=f"/shop/{number}.md"))
    replies("The deposit is 2400 Euro [K1].", True)
    _ask("How high is the deposit?", filled)

    prompts = replies("What does the deposit cost?", "2400 Euro [K1].", True)
    _, stream = _ask("What does it cost?", filled)
    assert "The deposit is 2400 Euro" in prompts[0][-1]["content"]
    assert "What does it cost?\n(What does the deposit cost?)" in prompts[1][-1]["content"]
    assert "The deposit is 2400 Euro" in prompts[1][-1]["content"]
    assert stream.evidence


def test_lists_collect_entries_from_all_documents(
    store: DocumentStore, embedder: FakeEmbedder, replies: Replies
) -> None:
    indexer = Indexer(store, embedder)  # type: ignore[arg-type]
    for number in range(14):
        indexer.add(ingest_text(f"invoice amount {number} Euro", source=f"/{number}.md"))
    indexer.add(ingest_text("Cats sleep.", source="/cats.md"))
    prompts = replies("NO_ANSWER")
    _ask("List every invoice amount", store)
    context = prompts[0][-1]["content"]
    assert all(f"invoice amount {number} Euro" in context for number in range(14))
    assert "Cats sleep" not in context


def test_model_failure_is_reported_and_not_stored(
    filled: DocumentStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object, **__: object) -> str:
        raise ConnectionError("offline")

    monkeypatch.setattr(rag, "ask", fail)
    with pytest.raises(ChatError, match="offline"):
        _ask("How high is the deposit?", filled)
    assert get_messages() == []


def test_inventory_is_answered_without_a_model(filled: DocumentStore) -> None:
    visible, stream = _ask("What is in my Kessel?", filled)
    assert "essay.pdf" in visible
    assert "/docs/" not in visible
    assert is_inventory_response(stream.full_answer)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("/bestand", True),
        ("/inventory", True),
        ("Was ist in meinem Kessel?", True),
        ("Welche Dokumente habe ich?", True),
        ("Was habe ich gespeichert?", True),
        ("Show my library", True),
        ("Which files do I have?", True),
        ("Was hast du über Michael Jackson im Kessel?", False),
    ],
)
def test_inventory_questions_are_recognized(question: str, expected: bool) -> None:
    assert is_inventory_query(question) is expected
