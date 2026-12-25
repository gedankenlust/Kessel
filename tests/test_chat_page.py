"""Tests for the chat page in the real window."""

import threading
from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QFocusEvent, QGuiApplication
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from kessel import rag
from kessel.chat_history import add_message, get_conversations, get_messages
from kessel.desktop import KesselWindow
from kessel.i18n import t
from kessel.llm import Cancelled
from kessel.pages import chat
from kessel.pages.chat import markdown_to_html
from tests.window import add_note, idle, wait


def _bubbles(window: KesselWindow) -> list[str]:
    QApplication.processEvents()
    labels = window.chat_page._scroll.findChildren(QLabel, "chatBubbleText")
    return [label.text() for label in labels if label.isVisible()]


def _ask(window: KesselWindow, question: str) -> None:
    window.select_page("chat")
    window.chat_page.input.setPlainText(question)
    window.chat_page.ask()


class SlowModel:
    """Answers only after the test lets it, unless it is cancelled before."""

    def __init__(self) -> None:
        self.asked, self.resume = threading.Event(), threading.Event()
        self.ignore_cancel = False
        self.answers = ["2400 Euro [K1].", '{"supported": true}']

    def __call__(
        self, *_: object, is_cancelled: Callable[[], bool] | None = None, **__: object
    ) -> str:
        self.asked.set()
        assert self.resume.wait(15)
        if is_cancelled is not None and is_cancelled() and not self.ignore_cancel:
            raise Cancelled
        return self.answers.pop(0)


@pytest.fixture
def model(monkeypatch: pytest.MonkeyPatch) -> SlowModel:
    model = SlowModel()
    monkeypatch.setattr(rag, "ask", model)
    return model


def test_question_is_answered_with_sources(window: KesselWindow, model: SlowModel) -> None:
    add_note(window, "The deposit is 2400 Euro.")
    _ask(window, "How high is the deposit?")
    page = window.chat_page
    assert page.send.text() == t("chat.stop")
    wait(model.asked.is_set)
    wait(lambda: page.step.text() == t("chat.step_answer"))
    model.resume.set()
    idle(window)
    texts = _bubbles(window)
    assert len(texts) == 2
    assert "2400 Euro <b>[1]</b>" in texts[1]
    assert page.send.text() == t("chat.send")
    assert not page.send.isEnabled()

    copy = next(
        button for button in page.findChildren(QPushButton) if button.text() == t("chat.copy")
    )
    copy.click()
    copied = QGuiApplication.clipboard().text()
    assert copied.startswith("2400 Euro [1].")
    assert "kessel:" not in copied


def test_stopping_gives_the_question_back(window: KesselWindow, model: SlowModel) -> None:
    add_note(window, "The deposit is 2400 Euro.")
    _ask(window, "How high is the deposit?")
    wait(model.asked.is_set)
    page = window.chat_page
    page.send.click()
    assert not page.busy  # At once, even if the model has not noticed yet.
    assert page.input.toPlainText() == "How high is the deposit?"
    assert _bubbles(window) == []
    model.resume.set()
    idle(window)
    assert _bubbles(window) == []
    assert get_conversations() == []


def test_new_question_right_after_stopping_gets_its_own_answer(
    window: KesselWindow, model: SlowModel
) -> None:
    add_note(window, "The deposit is 2400 Euro.")
    _ask(window, "How high is the deposit?")
    wait(model.asked.is_set)
    QTest.keyClick(window.chat_page.input, Qt.Key.Key_Escape)
    assert not window.chat_page.busy
    _ask(window, "What about the deposit?")
    model.resume.set()
    idle(window)
    texts = _bubbles(window)
    assert len(texts) == 2
    assert "What about the deposit?" in texts[0]
    assert len(get_messages(window.chat_page.session)) == 2


def test_answer_finished_while_stopping_is_shown(window: KesselWindow, model: SlowModel) -> None:
    add_note(window, "The deposit is 2400 Euro.")
    _ask(window, "How high is the deposit?")
    wait(model.asked.is_set)
    model.ignore_cancel = True
    window.chat_page.stop()
    model.resume.set()
    idle(window)
    stored = get_messages(window.chat_page.session)
    assert len(_bubbles(window)) == len(stored)


def test_failed_answer_is_explained(window: KesselWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_: object, **__: object) -> str:
        raise RuntimeError("model missing")

    monkeypatch.setattr(rag, "ask", fail)
    add_note(window, "The deposit is 2400 Euro.")
    _ask(window, "How high is the deposit?")
    idle(window)
    assert not window.chat_page.busy
    assert window._toast is not None
    assert "model missing" in window._toast.label.text()


def test_several_chats_are_kept_apart(window: KesselWindow) -> None:
    add_message("user", "First question", session_id="a")
    add_message("assistant", "First answer", session_id="a")
    add_message("user", "Second question", session_id="b")
    page = window.chat_page
    window.select_page("chat")
    page.show_latest()
    assert page.session == "b"
    page.conversations.setCurrentIndex(page.conversations.findData("a"))
    assert "First answer" in _bubbles(window)[1]

    page.start_new()
    assert _bubbles(window) == []
    assert page.conversations.currentText() == t("chat.new")

    page.conversations.setCurrentIndex(page.conversations.findData("a"))
    page.delete()
    assert page.session == "b"
    assert [chat.id for chat in get_conversations()] == ["b"]


def test_chat_can_be_exported(
    window: KesselWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "chat.md"
    monkeypatch.setattr(chat.QFileDialog, "getSaveFileName", lambda *_: (str(path), ""))
    add_message("user", "How high is the deposit?", session_id="a")
    add_message("assistant", "2400 Euro", session_id="a")
    window.chat_page.show_latest()
    window.chat_page._on_export()
    assert path.read_text() == (
        f"## {t('chat.you')}\n\nHow high is the deposit?\n\n## Kessel\n\n2400 Euro\n"
    )


def test_short_question_gets_a_short_bubble(window: KesselWindow) -> None:
    add_message("user", "Hi", session_id="a")
    add_message("user", "Long question " * 40, session_id="a")
    window.select_page("chat")
    window.chat_page.show_latest()
    idle(window)
    labels = window.chat_page._scroll.findChildren(QLabel, "chatBubbleText")
    short, long = [label for label in labels if label.isVisible()]
    assert short.width() < 100
    assert long.width() > 400
    assert long.height() > 3 * short.height()


def test_text_cannot_inject_html_or_remote_images() -> None:
    rendered = markdown_to_html("<script>x</script> ![a](https://tracker.test/p.png) **b** [K2]")
    assert "<script" not in rendered
    assert "<img" not in rendered
    assert "<strong>b</strong>" in rendered
    assert "<b>[2]</b>" in rendered


def test_the_whole_question_field_shows_the_focus(window: KesselWindow) -> None:
    page = window.chat_page
    for kind, lit in ((QEvent.Type.FocusIn, True), (QEvent.Type.FocusOut, False)):
        QApplication.sendEvent(page.input, QFocusEvent(kind))
        assert page._composer.property("focused") is lit
