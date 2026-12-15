"""Tests for the stored chat history."""

from kessel.chat_history import add_message, clear_history, get_messages, get_sessions


def test_limit_returns_the_latest_messages_in_order() -> None:
    for number in range(20):
        add_message("user", str(number))
    assert [message["content"] for message in get_messages(limit=3)] == ["17", "18", "19"]
    assert len(get_messages()) == 20


def test_sessions_are_separate() -> None:
    add_message("user", "A", session_id="a")
    add_message("assistant", "B", session_id="b")
    assert set(get_sessions()) == {"a", "b"}
    clear_history("a")
    assert get_messages("a") == []
    assert [message["content"] for message in get_messages("b")] == ["B"]
