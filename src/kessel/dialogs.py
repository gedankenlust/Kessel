"""Dialogs of the desktop app, except for the settings."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QGuiApplication, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLineEdit,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from kessel.evidence import display_source_name
from kessel.i18n import t, tn
from kessel.models import DocumentChunk
from kessel.pages.base import button, label
from kessel.reader import join_chunks
from kessel.widgets import has_original, open_original


def _dialog(parent: QWidget | None, title: str, width: int) -> tuple[QDialog, QVBoxLayout]:
    dialog = QDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setMinimumWidth(width)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(24, 24, 24, 24)
    layout.setSpacing(12)
    return dialog, layout


def ask_text(
    parent: QWidget | None, title: str, hint: str, value: str, choices: Sequence[str] = ()
) -> str:
    """Ask for a line of text, optionally with suggestions; return "" if cancelled."""
    dialog, layout = _dialog(parent, title, 420)
    layout.addWidget(label(title, "sectionTitle"))
    layout.addWidget(label(hint, "hintLabel", wrap=True))
    box = QComboBox()
    field = QLineEdit(value)
    if choices:
        box.setEditable(True)
        box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        box.addItems(list(choices))
        box.setCurrentText(value)
        layout.addWidget(box)
    else:
        field.selectAll()
        layout.addWidget(field)
    buttons = QHBoxLayout()
    buttons.setSpacing(10)
    buttons.addStretch()
    cancel = button(t("settings.cancel"), dialog.reject, "secondary")
    cancel.setAutoDefault(False)
    buttons.addWidget(cancel)
    save = button(t("settings.save"), dialog.accept)
    save.setDefault(True)
    buttons.addWidget(save)
    layout.addLayout(buttons)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return ""
    return " ".join((box.currentText() if choices else field.text()).split())


class DocumentDialog(QDialog):
    """Read a stored document, starting at the section the user came for."""

    def __init__(
        self,
        parent: QWidget | None,
        source: str,
        chunks: Sequence[DocumentChunk],
        colors: dict[str, str],
        chunk_id: str = "",
    ) -> None:
        super().__init__(parent)
        name = display_source_name(source)
        self.setWindowTitle(name)
        self.setMinimumSize(620, 480)
        self.resize(760, 640)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(10)
        layout.addWidget(label(name, "sectionTitle", wrap=True))

        text, spans = join_chunks(chunks)
        self.span = spans.get(chunk_id)
        details = [tn("library.chunks", len(chunks))]
        if self.span is not None:
            number = next(chunk.index for chunk in chunks if chunk.id == chunk_id) + 1
            details.append(t("reader.marked", section=number))
        elif chunk_id:
            details.append(t("chat.evidence_missing"))
        layout.addWidget(label(" · ".join(details), "hintLabel"))

        self.find_input = QLineEdit()
        self.find_input.setPlaceholderText(t("reader.find"))
        self.find_input.setClearButtonEnabled(True)
        self.find_input.returnPressed.connect(self.find_next)
        layout.addWidget(self.find_input)

        self.text = QTextEdit()
        self.text.setObjectName("reader")
        self.text.setReadOnly(True)
        self.text.setPlainText(text)
        layout.addWidget(self.text, 1)
        if self.span is not None:
            self._mark(*self.span, colors["accentTint"])

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self._copy = button(t("reader.copy"), partial(self._copy_text, text), "ghost")
        self._copy.setAutoDefault(False)
        buttons.addWidget(self._copy)
        buttons.addStretch()
        if has_original(source):
            original = button(
                t("library.open_original"), partial(open_original, source), "secondary"
            )
            original.setAutoDefault(False)
            buttons.addWidget(original)
        close = button(t("toast.close"), self.accept, "secondary")
        close.setAutoDefault(False)
        buttons.addWidget(close)
        layout.addLayout(buttons)

    def _cursor(self, start: int, end: int) -> QTextCursor:
        # Qt counts UTF-16 units, Python counts characters: an emoji is two for Qt.
        text = self.text.toPlainText()
        cursor = QTextCursor(self.text.document())
        cursor.setPosition(len(text[:start].encode("utf-16-le")) // 2)
        cursor.setPosition(
            len(text[:end].encode("utf-16-le")) // 2, QTextCursor.MoveMode.KeepAnchor
        )
        return cursor

    def _mark(self, start: int, end: int, color: str) -> None:
        marked = QTextCharFormat()
        marked.setBackground(QColor(color))
        self._cursor(start, end).mergeCharFormat(marked)
        # The place is only known once the dialog has its final size.
        QTimer.singleShot(0, self, partial(self._scroll_to, start))

    def _scroll_to(self, position: int) -> None:
        self.text.setTextCursor(self._cursor(position, position))
        bar = self.text.verticalScrollBar()
        bar.setValue(bar.value() + self.text.cursorRect().top() - self.text.height() // 4)

    def find_next(self) -> None:
        """Jump to the next match and start again at the top after the last one."""
        words = self.find_input.text()
        if words and not self.text.find(words):
            self.text.moveCursor(QTextCursor.MoveOperation.Start)
            self.text.find(words)

    def _copy_text(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self._copy.setText(t("chat.copied").upper())


def choose_health_action(parent: QWidget, missing: Sequence[str], error: str | None) -> str:
    """Explain what is wrong with Ollama; return "retry", "settings", "pull" or ""."""
    dialog, layout = _dialog(parent, t("health.title"), 460)
    layout.addWidget(label(t("health.title"), "sectionTitle"))
    message = (
        t("health.connection_error", error=error)
        if error
        else t("health.missing_models", models="\n".join(missing))
    )
    layout.addWidget(label(message, "bodyLabel", wrap=True))
    if not error:
        layout.addWidget(label(t("health.hint"), "hintLabel", wrap=True))
    layout.addSpacing(8)

    chosen = [""]

    def choose(action: str) -> None:
        chosen[0] = action
        dialog.accept()

    actions = [("retry", "health.retry")]
    if not error:
        actions = [("settings", "nav.settings"), ("pull", "health.pull_models")]
    buttons = QHBoxLayout()
    buttons.setSpacing(10)
    buttons.addWidget(button(t("health.continue_anyway"), dialog.reject, "ghost"))
    buttons.addStretch()
    for position, (action, key) in enumerate(actions, start=1):
        name = "" if position == len(actions) else "secondary"
        handler: Callable[[], object] = partial(choose, action)
        buttons.addWidget(button(t(key), handler, name))
    layout.addLayout(buttons)
    dialog.setWindowModality(Qt.WindowModality.WindowModal)
    dialog.exec()
    return chosen[0]
