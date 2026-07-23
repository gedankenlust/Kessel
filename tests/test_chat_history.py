"""Tests für den persistenten Chat-Verlauf."""

from pathlib import Path

import pytest

from kessel.chat_history import add_message, clear_history, get_messages, get_sessions
from kessel.config import Settings, reset_settings


@pytest.fixture
def temp_chat_history(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("KESSEL_DATA_DIR", str(tmp_path / "data"))
    reset_settings()
    settings = Settings(data_dir=tmp_path / "data")
    settings.ensure_dirs()
    monkeypatch.setattr("kessel.config._settings", settings)


def test_add_and_get_messages(temp_chat_history: None) -> None:
    clear_history()
    add_message("user", "Hallo")
    add_message("assistant", "Hallo zurück")

    messages = get_messages()
    assert len(messages) == 2
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == "Hallo"
    assert messages[1]["role"] == "assistant"


def test_clear_history(temp_chat_history: None) -> None:
    clear_history()
    add_message("user", "Test")
    clear_history()
    assert len(get_messages()) == 0


def test_sessions(temp_chat_history: None) -> None:
    clear_history("session-a")
    clear_history("session-b")
    add_message("user", "A", session_id="session-a")
    add_message("user", "B", session_id="session-b")

    sessions = get_sessions()
    assert "session-a" in sessions
    assert "session-b" in sessions
