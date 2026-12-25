"""Tests for the stored chat history."""

from kessel.chat_history import (
    add_message,
    clear_all,
    clear_history,
    get_conversations,
    get_messages,
)


def test_limit_returns_the_latest_messages_in_order() -> None:
    for number in range(20):
        add_message("user", str(number))
    assert [message["content"] for message in get_messages(limit=3)] == ["17", "18", "19"]
    assert len(get_messages()) == 20


def test_sessions_are_separate() -> None:
    add_message("user", "A", session_id="a")
    add_message("assistant", "B", session_id="b")
    clear_history("a")
    assert get_messages("a") == []
    assert [message["content"] for message in get_messages("b")] == ["B"]


def test_conversations_are_named_after_their_first_question() -> None:
    add_message("user", "How high\nis the deposit?", session_id="a")
    add_message("user", "What does Example Author say?", session_id="b")
    add_message("assistant", "2400 Euro", session_id="a")
    assert [(chat.id, chat.title) for chat in get_conversations()] == [
        ("a", "How high is the deposit?"),
        ("b", "What does Example Author say?"),
    ]
    clear_all()
    assert get_conversations() == []
