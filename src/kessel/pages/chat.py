"""Ask questions about everything that is stored."""

from __future__ import annotations

import html
import re
from functools import partial
from pathlib import Path

import markdown
from PySide6.QtCore import QEvent, QObject, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from kessel.chat_history import clear_history, get_conversations, get_messages, new_session_id
from kessel.evidence import (
    EvidenceRef,
    display_source_name,
    is_general_knowledge,
    is_inventory_response,
    legacy_sources,
    parse_evidence,
    parse_no_evidence_question,
    strip_markers,
)
from kessel.i18n import t
from kessel.pages.base import Host, Page, button, clear_layout, empty_state, label, spinner
from kessel.voice import VoiceInput
from kessel.widgets import button_icon
from kessel.worker import Worker

_MAX_EVIDENCE_CHIPS = 6
_MAX_MESSAGES = 200
_TITLE_CHARS = 60
_BUBBLE_WIDTH = 520
_SLOW_ANSWER_MS = 20_000


def markdown_to_html(text: str) -> str:
    """Render Markdown while keeping raw HTML and remote images out."""
    converted = markdown.Markdown(extensions=["nl2br", "sane_lists"]).convert(html.escape(text))
    converted = re.sub(r"<img[^>]*>", "", converted, flags=re.IGNORECASE)
    return re.sub(r"\[K(\d+)\]", r"<b>[\1]</b>", converted)


def answer_text(content: str) -> str:
    """Return an answer as plain Markdown with the names of its sources."""
    text = re.sub(r"\[K(\d+)\]", r"[\1]", strip_markers(content))
    sources = [
        f"[{number}] {display_source_name(ref.source)}, "
        + t("chat.evidence_section", section=ref.index + 1)
        for number, ref in enumerate(parse_evidence(content), start=1)
    ]
    return "\n\n".join([text, "\n".join(sources)]) if sources else text


def conversation_to_markdown(messages: list[dict[str, str]]) -> str:
    """Return a whole chat as a Markdown document."""
    parts = []
    for message in messages:
        own = message["role"] == "user"
        body = message["content"] if own else answer_text(message["content"])
        parts.append(f"## {t('chat.you') if own else t('app.title')}\n\n{body.strip()}")
    return "\n\n".join(parts) + "\n"


class ChatPage(Page):
    """One or more conversations with the library."""

    def __init__(self, host: Host) -> None:
        super().__init__(host)
        self._request: Worker | None = None
        self._token: object = None
        self._question = ""
        self._question_row: QHBoxLayout | None = None
        self._typing_row: QHBoxLayout | None = None
        conversations = get_conversations()
        self.session = conversations[0].id if conversations else new_session_id()

        page_layout = QHBoxLayout(self)
        page_layout.setContentsMargins(28, 24, 28, 24)
        column = QWidget()
        column.setMaximumWidth(720)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        page_layout.addStretch(1)
        page_layout.addWidget(column, 100)
        page_layout.addStretch(1)

        layout.addWidget(self._build_toolbar())
        layout.addWidget(self._build_messages(), 1)
        self._empty = empty_state(t("chat.empty_title"), t("chat.empty_sub"))
        layout.addWidget(self._empty, 1)
        layout.addWidget(self._build_composer())
        self._sync_composer()
        self.reload()

    # -- layout -----------------------------------------------------------------------------

    def _build_toolbar(self) -> QWidget:
        self._toolbar = QWidget()
        row = QHBoxLayout(self._toolbar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)
        self.conversations = QComboBox()
        self.conversations.setAccessibleName(t("chat.conversations"))
        self.conversations.setMinimumWidth(120)
        self.conversations.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.conversations.currentIndexChanged.connect(self._on_conversation_chosen)
        row.addWidget(self.conversations, 1)
        row.addSpacing(6)
        self._new = button(t("chat.new"), self.start_new, "ghost")
        self._export = button(t("chat.export"), self._on_export, "ghost")
        self._clear = button(t("chat.clear"), self.delete, "ghost")
        for widget in (self._new, self._export, self._clear):
            row.addWidget(widget)
        return self._toolbar

    def _build_messages(self) -> QWidget:
        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        self._messages = QVBoxLayout(container)
        self._messages.setContentsMargins(0, 0, 4, 0)
        self._messages.setSpacing(10)
        self._messages.addStretch()
        self._scroll.setWidget(container)
        # New messages can still grow after insertion, so follow the actual range.
        bar = self._scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _low, high: bar.setValue(high))
        return self._scroll

    def _build_composer(self) -> QWidget:
        self._composer = composer = QFrame()
        composer.setObjectName("composerFrame")
        row = QHBoxLayout(composer)
        row.setContentsMargins(6, 6, 6, 6)
        row.setSpacing(6)
        self.input = QTextEdit()
        self.input.setObjectName("chatComposerInput")
        self.input.setAcceptRichText(False)
        self.input.installEventFilter(self)
        self.input.textChanged.connect(self._sync_composer)
        row.addWidget(self.input, 1)

        self._voice = VoiceInput(self)
        self._mic = QPushButton()
        self._mic.setObjectName("ghost")
        self._mic.setIconSize(QSize(20, 20))
        self._mic.setFixedSize(44, 44)
        self._mic.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mic.clicked.connect(self._voice.toggle)
        self._voice.changed.connect(self.apply_theme)
        self._voice.transcribed.connect(self._on_transcribed)
        self._voice.record_failed.connect(partial(self._on_voice_failed, "chat.microphone_error"))
        self._voice.transcription_failed.connect(
            partial(self._on_voice_failed, "chat.transcription_error")
        )
        self.apply_theme()
        row.addWidget(self._mic, alignment=Qt.AlignmentFlag.AlignBottom)
        self.send = button(t("chat.send"), self._on_send_or_stop)
        self.send.setFixedHeight(44)
        row.addWidget(self.send, alignment=Qt.AlignmentFlag.AlignBottom)
        return composer

    def activate(self) -> None:
        """Start typing right away."""
        self.input.setFocus()

    def apply_theme(self) -> None:
        """Update the microphone, whose icon also shows its state."""
        recording = self._voice.recording
        colors = self.host.colors
        icon = button_icon("stop" if recording else "mic", colors["textMuted"], colors["text"])
        text = t("chat.microphone_stop" if recording else "chat.microphone")
        self._mic.setIcon(icon)
        self._mic.setToolTip(text)
        self._mic.setAccessibleName(text)
        self._mic.setEnabled(not self._voice.transcribing)
        waiting = "chat.transcribing" if self._voice.transcribing else "chat.placeholder"
        self.input.setPlaceholderText(t("chat.recording" if recording else waiting))

    def _on_transcribed(self, text: str) -> None:
        self.input.setPlainText(f"{self.input.toPlainText()} {text}".strip())

    def _on_voice_failed(self, key: str, message: str) -> None:
        self.host.show_toast(f"{t(key)}: {message}", kind="error", duration_ms=8000)

    @property
    def busy(self) -> bool:
        """Whether an answer is on its way."""
        return self._request is not None

    def _sync_composer(self) -> None:
        """Grow with the text and allow sending only when there is something to send."""
        height = int(self.input.document().size().height()) + 18
        self.input.setFixedHeight(max(44, min(140, height)))
        self.input.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if height > 140
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        has_text = bool(self.input.toPlainText().strip())
        self.send.setEnabled(self.busy or has_text)

    def eventFilter(self, source: QObject, event: QEvent) -> bool:
        """Send with Return, start a new line with Shift+Return, stop with Escape."""
        if source is self.input and event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            # The whole field lights up, not only the text area inside it.
            self._composer.setProperty("focused", event.type() == QEvent.Type.FocusIn)
            self._composer.style().unpolish(self._composer)
            self._composer.style().polish(self._composer)
        if source is self.input and event.type() == QEvent.Type.KeyPress:
            key = event.key()  # type: ignore[attr-defined]
            shift = event.modifiers() & Qt.KeyboardModifier.ShiftModifier  # type: ignore[attr-defined]
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not shift:
                self.ask()
                return True
            if key == Qt.Key.Key_Escape and self.busy:
                self.stop()
                return True
        return super().eventFilter(source, event)

    # -- conversations ----------------------------------------------------------------------

    def reload(self) -> None:
        """Show the current conversation as it is stored."""
        clear_layout(self._messages)
        self._messages.addStretch()
        self._typing_row = self._question_row = None
        for message in get_messages(self.session, limit=_MAX_MESSAGES):
            self._append_message(message["role"], message["content"])
        self._sync_state()

    def _sync_state(self) -> None:
        has_messages = self._messages.count() > 1
        self._scroll.setVisible(has_messages)
        self._empty.setVisible(not has_messages)
        with QSignalBlocker(self.conversations):
            self.conversations.clear()
            stored = get_conversations()
            if all(conversation.id != self.session for conversation in stored):
                self.conversations.addItem(t("chat.new"), self.session)
            for conversation in stored:
                title = conversation.title
                if len(title) > _TITLE_CHARS:
                    title = f"{title[:_TITLE_CHARS]}…"
                self.conversations.addItem(title, conversation.id)
            self.conversations.setCurrentIndex(self.conversations.findData(self.session))
        self._toolbar.setVisible(bool(stored))
        self.conversations.setEnabled(not self.busy)
        self._new.setEnabled(not self.busy and has_messages)
        for widget in (self._export, self._clear):
            widget.setEnabled(not self.busy and has_messages)

    def _on_conversation_chosen(self, _index: int) -> None:
        self.session = str(self.conversations.currentData())
        self.reload()

    def start_new(self) -> None:
        """Start a chat that knows nothing about the previous one."""
        if not self.busy:
            self.session = new_session_id()
            self.reload()
            self.input.setFocus()

    def delete(self) -> None:
        """Delete the current chat after a question."""
        if self.host.confirm(t("chat.clear"), t("chat.clear_confirm")):
            clear_history(self.session)
            self.show_latest()
            self.host.show_toast(t("toast.chat_deleted"))

    def show_latest(self) -> None:
        """Continue with the most recent chat, or a new one."""
        stored = get_conversations()
        self.session = stored[0].id if stored else new_session_id()
        self.reload()

    def _on_export(self) -> None:
        name = re.sub(r"[^\w -]+", "", self.conversations.currentText()).strip() or "Kessel"
        path, _ = QFileDialog.getSaveFileName(
            self, t("chat.export"), str(Path.home() / f"{name}.md"), "Markdown (*.md)"
        )
        if not path:
            return
        try:
            text = conversation_to_markdown(get_messages(self.session))
            Path(path).write_text(text, encoding="utf-8")
        except OSError as exc:
            self.host.show_toast(t("error.save", error=exc), kind="error", duration_ms=8000)
        else:
            self.host.show_toast(t("toast.exported", name=Path(path).name), kind="success")

    # -- messages ---------------------------------------------------------------------------

    def _append_row(self, bubble: QWidget, own: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        if own:
            row.addStretch(1)
            row.addWidget(bubble)
        else:
            row.addWidget(bubble, 8)
            row.addStretch(1)
        self._messages.insertLayout(self._messages.count() - 1, row)
        return row

    def _remove_row(self, row: QHBoxLayout | None) -> None:
        if row is not None:
            clear_layout(row)
            self._messages.removeItem(row)

    def _append_message(self, role: str, content: str) -> QHBoxLayout:
        own = role == "user"
        return self._append_row(self._bubble(content, own), own)

    def _bubble(self, content: str, own: bool) -> QFrame:
        bubble = QFrame()
        bubble.setObjectName("chatBubbleUser" if own else "chatBubbleAssistant")
        layout = QVBoxLayout(bubble)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        text = QLabel(markdown_to_html(content if own else strip_markers(content)))
        text.setObjectName("chatBubbleText")
        text.setTextFormat(Qt.TextFormat.RichText)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.ensurePolished()
        # A short question gets a short bubble. Only longer ones wrap.
        if not own or text.sizeHint().width() > _BUBBLE_WIDTH:
            text.setWordWrap(True)
            if own:
                text.setFixedWidth(_BUBBLE_WIDTH)
        layout.addWidget(text)
        if own:
            return bubble

        evidence = parse_evidence(content)
        chips: list[QWidget] = [
            self._evidence_chip(number, ref) for number, ref in enumerate(evidence, start=1)
        ]
        if not chips:
            chips = [
                label(display_source_name(source), "sourceChip")
                for source in legacy_sources(content)
            ]
        if chips:
            grid = QGridLayout()
            grid.setSpacing(6)
            for position, chip in enumerate(chips[:_MAX_EVIDENCE_CHIPS]):
                grid.addWidget(chip, position // 2, position % 2)
            grid.setColumnStretch(2, 1)
            layout.addLayout(grid)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        if is_general_knowledge(content):
            footer.addWidget(label(t("chat.general_knowledge_badge"), "knowledgeBadge"))
        if is_inventory_response(content):
            footer.addWidget(label(t("chat.inventory_badge"), "knowledgeBadge"))
        question = parse_no_evidence_question(content)
        if question:
            fallback = button(
                t("chat.use_general_knowledge"), partial(self.ask_general, question), "secondary"
            )
            footer.addWidget(fallback)
        footer.addStretch()
        copy = QPushButton(t("chat.copy"))
        copy.setObjectName("expandToggle")
        copy.setCursor(Qt.CursorShape.PointingHandCursor)
        copy.clicked.connect(partial(self._copy, content, copy))
        footer.addWidget(copy)
        layout.addLayout(footer)
        return bubble

    @staticmethod
    def _copy(content: str, source: QPushButton, *_: object) -> None:
        QGuiApplication.clipboard().setText(answer_text(content))
        source.setText(t("chat.copied"))
        QTimer.singleShot(2000, source, lambda: source.setText(t("chat.copy")))

    def _evidence_chip(self, number: int, ref: EvidenceRef) -> QPushButton:
        name = display_source_name(ref.source)
        shortened = name if len(name) <= 34 else f"{name[:33]}…"
        section = t("chat.evidence_section", section=ref.index + 1)
        chip = QPushButton(f"{number}  {shortened} · {section}")
        chip.setObjectName("sourceChip")
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setToolTip(t("chat.evidence"))
        chip.clicked.connect(lambda: self.host.open_document(ref.source, ref.chunk_id))
        return chip

    # -- answers ----------------------------------------------------------------------------

    def _on_send_or_stop(self) -> None:
        if self.busy:
            self.stop()
        else:
            self.ask()

    def ask(self) -> None:
        """Send the question in the input."""
        question = self.input.toPlainText().strip()
        if not question or self.busy:
            return
        self._question_row = self._append_message("user", question)
        self._question = question
        self.input.clear()
        self._start("chat", question)

    def ask_general(self, question: str) -> None:
        """Answer without sources, only after an explicit click."""
        if not self.busy:
            self._question, self._question_row = "", None
            self._start("chat_general", question)

    def _start(self, task: str, question: str) -> None:
        bubble = QFrame()
        bubble.setObjectName("chatBubbleAssistant")
        layout = QVBoxLayout(bubble)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)
        row = QHBoxLayout()
        self.step = label(t("chat.thinking"), "typingIndicator")
        row.addWidget(self.step)
        row.addWidget(spinner())
        row.addStretch()
        layout.addLayout(row)
        slow = label(t("chat.slow"), "hintLabel", wrap=True)
        slow.hide()
        layout.addWidget(slow)
        QTimer.singleShot(_SLOW_ANSWER_MS, slow, slow.show)
        self._typing_row = self._append_row(bubble, own=False)

        # The outcome of a stopped request can still arrive, so each one is told apart.
        self._token = token = object()
        self._request = self.host.run(
            task,
            partial(self._on_answer, token),
            partial(self._on_failed, token),
            partial(self._on_step, token),
            question=question,
            session_id=self.session,
        )
        self._set_busy(True)

    def _set_busy(self, busy: bool) -> None:
        if not busy:
            self._request = None
            self._token = None
            self._remove_row(self._typing_row)
            self._typing_row = None
        self.send.setText(t("chat.stop" if busy else "chat.send"))
        self._sync_composer()
        self._sync_state()

    def stop(self) -> None:
        """Stop the answer and give the question back for another try."""
        if self._request is None:
            return
        self._request.cancel()
        self._remove_row(self._question_row)
        self._question_row = None
        if self._question and not self.input.toPlainText().strip():
            self.input.setPlainText(self._question)
        self._set_busy(False)

    def _on_step(self, token: object, step: str) -> None:
        if token is self._token:
            self.step.setText(t(f"chat.step_{step}"))

    def _on_answer(self, token: object, answer: str) -> None:
        if token is not self._token:
            # It was finished in the very moment the user stopped it, and is stored.
            if not self.busy:
                self.reload()
            return
        self._append_message("assistant", answer)
        self._set_busy(False)

    def _on_failed(self, token: object, message: str) -> None:
        if token is self._token:
            self._append_message("assistant", t("chat.error_response"))
            self._set_busy(False)
            self.host.show_toast(message, kind="error", duration_ms=8000)
