"""PySide6-Desktop-Oberfläche für Kessel — Studio-Dark-Edition."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import markdown
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from kessel.buckets import assign_buckets, list_buckets, refine_all_bucket_names
from kessel.chat_history import clear_history, get_messages
from kessel.config import get_settings
from kessel.embeddings import EmbeddingClient, EmbeddingError
from kessel.ingest import (
    ingest_directory,
    ingest_file,
    ingest_text,
    ingest_url,
    is_url,
)
from kessel.rag import ChatError, chat
from kessel.search import search
from kessel.store import DocumentStore

# Studio Dark · Linear/Vercel-inspiriert
# Hintergrund fast schwarz, violette Akzente, deutliche Hierarchie durch Ebenen.
DARK_STYLESHEET = """
/* Kessel · Studio Dark */

* {
    outline: none;
}

QMainWindow {
    background-color: #09090b;
}

QWidget {
    background-color: transparent;
    color: #fafafa;
}

KesselWindow #mainContent {
    background-color: #09090b;
}

KesselWindow #dropOverlay {
    background-color: rgba(139, 92, 246, 0.12);
    border: 2px dashed #8b5cf6;
    border-radius: 16px;
}

KesselWindow #dropOverlay QLabel {
    color: #c4b5fd;
    font-size: 18px;
    font-weight: 700;
}

/* Sidebar */
KesselWindow #sidebarFrame {
    background-color: #0f0f12;
    border-right: 1px solid #18181b;
}

KesselWindow #sidebarTitle {
    color: #fafafa;
    font-size: 22px;
    font-weight: 800;
    letter-spacing: -0.8px;
}

KesselWindow #sidebarSubtitle {
    color: #71717a;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.8px;
}

QPushButton#navButton {
    background-color: transparent;
    color: #a1a1aa;
    border: none;
    border-radius: 10px;
    padding: 12px 14px;
    font-weight: 600;
    font-size: 14px;
    text-align: left;
}

QPushButton#navButton:hover {
    background-color: #18181b;
    color: #fafafa;
}

QPushButton#navButton:checked {
    background-color: rgba(139, 92, 246, 0.12);
    color: #c4b5fd;
}

QPushButton#navButton:checked:hover {
    background-color: rgba(139, 92, 246, 0.18);
}

QLabel#navIcon {
    font-size: 16px;
    color: inherit;
    background-color: transparent;
    margin-right: 10px;
}

/* Header */
KesselWindow #headerFrame {
    background-color: #09090b;
    border-bottom: 1px solid #18181b;
}

KesselWindow #headerPageTitle {
    color: #fafafa;
    font-size: 22px;
    font-weight: 700;
    letter-spacing: -0.4px;
}

KesselWindow #headerPageSubtitle {
    color: #71717a;
    font-size: 13px;
}

/* Cards */
QFrame#card {
    background-color: #15151a;
    border: 1px solid #1f1f23;
    border-radius: 16px;
}

QFrame#cardElevated {
    background-color: #15151a;
    border: 1px solid #27272a;
    border-radius: 16px;
}

QFrame#searchResultCard {
    background-color: #15151a;
    border: 1px solid #1f1f23;
    border-radius: 14px;
    padding: 20px;
}

QFrame#searchResultCard:hover {
    border-color: #27272a;
    background-color: #18181b;
}

QFrame#bucketCard {
    background-color: #15151a;
    border: 1px solid #1f1f23;
    border-radius: 14px;
    padding: 18px;
}

QFrame#bucketCard:hover {
    border-color: #27272a;
    background-color: #18181b;
}

QFrame#badge {
    background-color: rgba(139, 92, 246, 0.12);
    color: #c4b5fd;
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 700;
}

QFrame#badgeSecondary {
    background-color: #27272a;
    color: #a1a1aa;
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}

QFrame#toast {
    background-color: #27272a;
    border: 1px solid #3f3f46;
    border-radius: 10px;
    padding: 12px 16px;
}

QFrame#toastSuccess {
    background-color: rgba(34, 197, 94, 0.12);
    border: 1px solid rgba(34, 197, 94, 0.25);
    border-radius: 10px;
    padding: 12px 16px;
}

QFrame#toastError {
    background-color: rgba(239, 68, 68, 0.12);
    border: 1px solid rgba(239, 68, 68, 0.25);
    border-radius: 10px;
    padding: 12px 16px;
}

QLabel#toastText {
    color: #fafafa;
    font-size: 13px;
    font-weight: 600;
}

QLabel#toastTextSuccess {
    color: #86efac;
    font-size: 13px;
    font-weight: 600;
}

QLabel#toastTextError {
    color: #fca5a5;
    font-size: 13px;
    font-weight: 600;
}

/* Buttons */
QPushButton {
    background-color: #8b5cf6;
    color: #ffffff;
    border: none;
    border-radius: 10px;
    padding: 10px 18px;
    font-weight: 600;
    font-size: 13px;
}

QPushButton:hover {
    background-color: #7c3aed;
}

QPushButton:pressed {
    background-color: #6d28d9;
}

QPushButton:disabled {
    background-color: #27272a;
    color: #52525b;
}

QPushButton#secondary {
    background-color: #18181b;
    color: #d4d4d8;
    border: 1px solid #27272a;
}

QPushButton#secondary:hover {
    background-color: #1f1f23;
    border-color: #3f3f46;
    color: #fafafa;
}

QPushButton#ghost {
    background-color: transparent;
    color: #a1a1aa;
    border: none;
    padding: 8px 12px;
}

QPushButton#ghost:hover {
    background-color: #18181b;
    color: #fafafa;
}

QPushButton#expandToggle {
    background-color: transparent;
    color: #8b5cf6;
    border: none;
    padding: 0px;
    font-size: 12px;
    font-weight: 600;
    text-align: left;
}

QPushButton#expandToggle:hover {
    color: #c4b5fd;
}

/* Inputs */
QLineEdit, QTextEdit {
    background-color: #0f0f12;
    border: 1px solid #27272a;
    border-radius: 10px;
    padding: 12px 14px;
    color: #fafafa;
    font-size: 14px;
}

QLineEdit:focus, QTextEdit:focus {
    border: 1px solid #8b5cf6;
}

QLineEdit::placeholder, QTextEdit::placeholder {
    color: #52525b;
}

QTextEdit {
    line-height: 1.6;
}

QComboBox {
    background-color: #0f0f12;
    border: 1px solid #27272a;
    border-radius: 10px;
    padding: 10px 14px;
    min-width: 120px;
    color: #fafafa;
}

QComboBox:focus { border: 1px solid #8b5cf6; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView {
    background-color: #15151a;
    border: 1px solid #27272a;
    border-radius: 10px;
    color: #fafafa;
    selection-background-color: rgba(139, 92, 246, 0.2);
}

QSpinBox {
    background-color: #0f0f12;
    border: 1px solid #27272a;
    border-radius: 10px;
    padding: 10px 14px;
    color: #fafafa;
}

/* Lists */
QListWidget {
    background-color: #15151a;
    border: 1px solid #1f1f23;
    border-radius: 14px;
    padding: 10px;
}

QListWidget::item {
    padding: 16px;
    border-radius: 10px;
    color: #d4d4d8;
    font-weight: 500;
}

QListWidget::item:hover {
    background-color: #1f1f23;
}

QListWidget::item:selected {
    background-color: rgba(139, 92, 246, 0.15);
    color: #c4b5fd;
}

/* Labels */
QLabel { color: #d4d4d8; }
QLabel#sectionLabel { color: #fafafa; font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.6px; }
QLabel#hintLabel { color: #71717a; font-size: 13px; line-height: 1.4; }
QLabel#statusLabel { color: #c4b5fd; font-size: 13px; font-weight: 600; }
QLabel#emptyLabel { color: #52525b; font-size: 15px; font-weight: 500; }
QLabel#emptyTitle { color: #fafafa; font-size: 18px; font-weight: 700; }
QLabel#emptySubtitle { color: #71717a; font-size: 13px; }
QLabel#sourceLabel { color: #71717a; font-size: 11px; }
QLabel#metricValue { color: #fafafa; font-size: 28px; font-weight: 800; }
QLabel#metricLabel { color: #71717a; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
QLabel#resultTitle { color: #fafafa; font-size: 14px; font-weight: 700; }
QLabel#resultPreview { color: #a1a1aa; font-size: 13px; line-height: 1.45; }
QLabel#bucketName { color: #fafafa; font-size: 15px; font-weight: 700; }
QLabel#bucketCount { color: #a1a1aa; font-size: 13px; }
QLabel#typingIndicator { color: #71717a; font-style: italic; font-size: 14px; }

QDialog { background-color: #09090b; }

QScrollBar:vertical { background: #18181b; width: 8px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #27272a; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: #3f3f46; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }

QScrollBar:horizontal { background: #18181b; height: 8px; border-radius: 4px; }
QScrollBar::handle:horizontal { background: #27272a; border-radius: 4px; min-width: 32px; }
QScrollBar::handle:horizontal:hover { background: #3f3f46; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }

QScrollArea { border: none; }
"""

LIGHT_STYLESHEET = """
/* Kessel · Studio Light */

* {
    outline: none;
}

QMainWindow {
    background-color: #ffffff;
}

QWidget {
    background-color: transparent;
    color: #18181b;
}

KesselWindow #mainContent {
    background-color: #ffffff;
}

KesselWindow #dropOverlay {
    background-color: rgba(139, 92, 246, 0.08);
    border: 2px dashed #8b5cf6;
    border-radius: 16px;
}

KesselWindow #dropOverlay QLabel {
    color: #7c3aed;
    font-size: 18px;
    font-weight: 700;
}

/* Sidebar */
KesselWindow #sidebarFrame {
    background-color: #fafafa;
    border-right: 1px solid #e4e4e7;
}

KesselWindow #sidebarTitle {
    color: #18181b;
    font-size: 22px;
    font-weight: 800;
    letter-spacing: -0.8px;
}

KesselWindow #sidebarSubtitle {
    color: #71717a;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.8px;
}

QPushButton#navButton {
    background-color: transparent;
    color: #52525b;
    border: none;
    border-radius: 10px;
    padding: 12px 14px;
    font-weight: 600;
    font-size: 14px;
    text-align: left;
}

QPushButton#navButton:hover {
    background-color: #f4f4f5;
    color: #18181b;
}

QPushButton#navButton:checked {
    background-color: rgba(139, 92, 246, 0.10);
    color: #7c3aed;
}

QPushButton#navButton:checked:hover {
    background-color: rgba(139, 92, 246, 0.16);
}

QLabel#navIcon {
    font-size: 16px;
    color: inherit;
    background-color: transparent;
    margin-right: 10px;
}

/* Header */
KesselWindow #headerFrame {
    background-color: #ffffff;
    border-bottom: 1px solid #e4e4e7;
}

KesselWindow #headerPageTitle {
    color: #18181b;
    font-size: 22px;
    font-weight: 700;
    letter-spacing: -0.4px;
}

KesselWindow #headerPageSubtitle {
    color: #71717a;
    font-size: 13px;
}

/* Cards */
QFrame#card {
    background-color: #ffffff;
    border: 1px solid #e4e4e7;
    border-radius: 16px;
}

QFrame#cardElevated {
    background-color: #ffffff;
    border: 1px solid #d4d4d8;
    border-radius: 16px;
}

QFrame#searchResultCard {
    background-color: #ffffff;
    border: 1px solid #e4e4e7;
    border-radius: 14px;
    padding: 20px;
}

QFrame#searchResultCard:hover {
    border-color: #d4d4d8;
    background-color: #fafafa;
}

QFrame#bucketCard {
    background-color: #ffffff;
    border: 1px solid #e4e4e7;
    border-radius: 14px;
    padding: 18px;
}

QFrame#bucketCard:hover {
    border-color: #d4d4d8;
    background-color: #fafafa;
}

QFrame#badge {
    background-color: rgba(139, 92, 246, 0.10);
    color: #7c3aed;
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 700;
}

QFrame#badgeSecondary {
    background-color: #f4f4f5;
    color: #71717a;
    border-radius: 6px;
    padding: 3px 8px;
    font-size: 11px;
    font-weight: 600;
}

QFrame#toast {
    background-color: #ffffff;
    border: 1px solid #e4e4e7;
    border-radius: 10px;
    padding: 12px 16px;
}

QFrame#toastSuccess {
    background-color: rgba(34, 197, 94, 0.10);
    border: 1px solid rgba(34, 197, 94, 0.20);
    border-radius: 10px;
    padding: 12px 16px;
}

QFrame#toastError {
    background-color: rgba(239, 68, 68, 0.10);
    border: 1px solid rgba(239, 68, 68, 0.20);
    border-radius: 10px;
    padding: 12px 16px;
}

QLabel#toastText {
    color: #18181b;
    font-size: 13px;
    font-weight: 600;
}

QLabel#toastTextSuccess {
    color: #16a34a;
    font-size: 13px;
    font-weight: 600;
}

QLabel#toastTextError {
    color: #dc2626;
    font-size: 13px;
    font-weight: 600;
}

/* Buttons */
QPushButton {
    background-color: #8b5cf6;
    color: #ffffff;
    border: none;
    border-radius: 10px;
    padding: 10px 18px;
    font-weight: 600;
    font-size: 13px;
}

QPushButton:hover {
    background-color: #7c3aed;
}

QPushButton:pressed {
    background-color: #6d28d9;
}

QPushButton:disabled {
    background-color: #f4f4f5;
    color: #a1a1aa;
}

QPushButton#secondary {
    background-color: #ffffff;
    color: #3f3f46;
    border: 1px solid #e4e4e7;
}

QPushButton#secondary:hover {
    background-color: #f4f4f5;
    border-color: #d4d4d8;
    color: #18181b;
}

QPushButton#ghost {
    background-color: transparent;
    color: #71717a;
    border: none;
    padding: 8px 12px;
}

QPushButton#ghost:hover {
    background-color: #f4f4f5;
    color: #18181b;
}

QPushButton#expandToggle {
    background-color: transparent;
    color: #7c3aed;
    border: none;
    padding: 0px;
    font-size: 12px;
    font-weight: 600;
    text-align: left;
}

QPushButton#expandToggle:hover {
    color: #6d28d9;
}

/* Inputs */
QLineEdit, QTextEdit {
    background-color: #ffffff;
    border: 1px solid #d4d4d8;
    border-radius: 10px;
    padding: 12px 14px;
    color: #18181b;
    font-size: 14px;
}

QLineEdit:focus, QTextEdit:focus {
    border: 1px solid #8b5cf6;
}

QLineEdit::placeholder, QTextEdit::placeholder {
    color: #a1a1aa;
}

QTextEdit {
    line-height: 1.6;
}

QComboBox {
    background-color: #ffffff;
    border: 1px solid #d4d4d8;
    border-radius: 10px;
    padding: 10px 14px;
    min-width: 120px;
    color: #18181b;
}

QComboBox:focus { border: 1px solid #8b5cf6; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView {
    background-color: #ffffff;
    border: 1px solid #d4d4d8;
    border-radius: 10px;
    color: #18181b;
    selection-background-color: rgba(139, 92, 246, 0.15);
}

QSpinBox {
    background-color: #ffffff;
    border: 1px solid #d4d4d8;
    border-radius: 10px;
    padding: 10px 14px;
    color: #18181b;
}

/* Lists */
QListWidget {
    background-color: #ffffff;
    border: 1px solid #e4e4e7;
    border-radius: 14px;
    padding: 10px;
}

QListWidget::item {
    padding: 16px;
    border-radius: 10px;
    color: #3f3f46;
    font-weight: 500;
}

QListWidget::item:hover {
    background-color: #f4f4f5;
}

QListWidget::item:selected {
    background-color: rgba(139, 92, 246, 0.12);
    color: #7c3aed;
}

/* Labels */
QLabel { color: #3f3f46; }
QLabel#sectionLabel { color: #18181b; font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.6px; }
QLabel#hintLabel { color: #71717a; font-size: 13px; line-height: 1.4; }
QLabel#statusLabel { color: #7c3aed; font-size: 13px; font-weight: 600; }
QLabel#emptyLabel { color: #a1a1aa; font-size: 15px; font-weight: 500; }
QLabel#emptyTitle { color: #18181b; font-size: 18px; font-weight: 700; }
QLabel#emptySubtitle { color: #71717a; font-size: 13px; }
QLabel#sourceLabel { color: #71717a; font-size: 11px; }
QLabel#metricValue { color: #18181b; font-size: 28px; font-weight: 800; }
QLabel#metricLabel { color: #71717a; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
QLabel#resultTitle { color: #18181b; font-size: 14px; font-weight: 700; }
QLabel#resultPreview { color: #52525b; font-size: 13px; line-height: 1.45; }
QLabel#bucketName { color: #18181b; font-size: 15px; font-weight: 700; }
QLabel#bucketCount { color: #71717a; font-size: 13px; }
QLabel#typingIndicator { color: #71717a; font-style: italic; font-size: 14px; }

QDialog { background-color: #ffffff; }

QScrollBar:vertical { background: #f4f4f5; width: 8px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #d4d4d8; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: #a1a1aa; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }

QScrollBar:horizontal { background: #f4f4f5; height: 8px; border-radius: 4px; }
QScrollBar::handle:horizontal { background: #d4d4d8; border-radius: 4px; min-width: 32px; }
QScrollBar::handle:horizontal:hover { background: #a1a1aa; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }

QScrollArea { border: none; }
"""


def _add_shadow(
    widget: QWidget, blur: int = 24, color: tuple[int, int, int, int] = (0, 0, 0, 80)
) -> None:
    """Fügt einem Widget einen weichen Drop-Shadow hinzu."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setColor(QColor(*color))
    effect.setOffset(0, 8)
    widget.setGraphicsEffect(effect)


class Toast(QWidget):
    """Kurze, automatisch ausblendende Statusmeldung."""

    def __init__(
        self, parent: QWidget, message: str, kind: str = "info", duration_ms: int = 3000
    ) -> None:
        super().__init__(parent)
        self.setObjectName(f"toast{kind.capitalize()}")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(10)

        self._label = QLabel(message)
        self._label.setObjectName(f"toastText{kind.capitalize()}")
        self._label.setWordWrap(True)
        layout.addWidget(self._label)

        close_btn = QPushButton("×")
        close_btn.setObjectName("ghost")
        close_btn.setFixedSize(24, 24)
        close_btn.setToolTip("Schließen")
        close_btn.clicked.connect(self.hide)
        layout.addWidget(close_btn)

        _add_shadow(self, blur=20, color=(0, 0, 0, 60))

        self.setMaximumWidth(380)
        self.adjustSize()
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)

        QTimer.singleShot(duration_ms, self._fade_out)

    def _fade_out(self) -> None:
        self._animation = QPropertyAnimation(self, b"windowOpacity")
        self._animation.setDuration(250)
        self._animation.setStartValue(1.0)
        self._animation.setEndValue(0.0)
        self._animation.setEasingCurve(QEasingCurve.Type.InOutQuad)
        self._animation.finished.connect(self.deleteLater)
        self._animation.start()


class Worker(QThread):
    """Hintergrund-Worker für blockierende Operationen."""

    finished = Signal(object)
    error = Signal(str)

    def __init__(self, task: str, **kwargs: Any) -> None:
        super().__init__()
        self.task = task
        self.kwargs = kwargs
        self._store = DocumentStore()
        self._embedder = EmbeddingClient()

    def run(self) -> None:
        try:
            result = self._execute()
            self.finished.emit(result)
        except (EmbeddingError, ChatError) as exc:
            self.error.emit(str(exc))
        except Exception as exc:
            self.error.emit(f"Unerwarteter Fehler: {exc}")

    def _execute(self) -> Any:
        if self.task == "add":
            text: str = self.kwargs["text"]
            chunks = ingest_text(text)
            if not chunks:
                return 0
            embeddings = self._embedder.embed_batch([c.content for c in chunks])
            buckets = assign_buckets(chunks, embeddings, store=self._store, embedder=self._embedder)
            return len(self._store.add(chunks, embeddings, buckets=buckets))

        if self.task == "ingest":
            path: Path = self.kwargs["path"]
            chunks = ingest_file(path) if path.is_file() else ingest_directory(path)
            if not chunks:
                return 0
            embeddings = self._embedder.embed_batch([c.content for c in chunks])
            buckets = assign_buckets(chunks, embeddings, store=self._store, embedder=self._embedder)
            return len(self._store.add(chunks, embeddings, buckets=buckets))

        if self.task == "ingest_url":
            url: str = self.kwargs["url"]
            chunks = ingest_url(url)
            if not chunks:
                return 0
            embeddings = self._embedder.embed_batch([c.content for c in chunks])
            buckets = assign_buckets(chunks, embeddings, store=self._store, embedder=self._embedder)
            return len(self._store.add(chunks, embeddings, buckets=buckets))

        if self.task == "search":
            query: str = self.kwargs["query"]
            bucket: str | None = self.kwargs.get("bucket")
            return search(query, store=self._store, embedder=self._embedder, filter_bucket=bucket)

        if self.task == "buckets":
            return list_buckets(self._store)

        if self.task == "refine_buckets":
            return refine_all_bucket_names(self._store)

        if self.task == "chat":
            question: str = self.kwargs["question"]
            return chat(question, store=self._store, embedder=self._embedder)

        if self.task == "stats":
            return {
                "chunks": self._store.count(),
                "buckets": len(list_buckets(self._store)),
            }

        return None


class SettingsDialog(QDialog):
    """Dialog für Kessel-Einstellungen."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Einstellungen")
        self.setMinimumWidth(480)

        self._settings = get_settings()
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        card = QFrame()
        card.setObjectName("cardElevated")
        _add_shadow(card, blur=32, color=(0, 0, 0, 100))
        form = QVBoxLayout(card)
        form.setContentsMargins(20, 20, 20, 20)
        form.setSpacing(16)

        url_label = QLabel("Ollama-URL")
        url_label.setObjectName("sectionLabel")
        form.addWidget(url_label)
        self._url_input = QLineEdit(self._settings.ollama_url)
        self._url_input.setToolTip("URL des lokal laufenden Ollama-Servers")
        form.addWidget(self._url_input)

        emb_label = QLabel("Embedding-Modell")
        emb_label.setObjectName("sectionLabel")
        form.addWidget(emb_label)
        self._emb_input = QLineEdit(self._settings.embedding_model)
        self._emb_input.setToolTip("Modell, das für Einbettungen verwendet wird")
        form.addWidget(self._emb_input)

        chat_label = QLabel("Chat-Modell")
        chat_label.setObjectName("sectionLabel")
        form.addWidget(chat_label)
        self._chat_input = QLineEdit(self._settings.chat_model)
        self._chat_input.setToolTip("Modell, das für Antworten im Chat verwendet wird")
        form.addWidget(self._chat_input)

        chunk_label = QLabel("Chunk-Größe")
        chunk_label.setObjectName("sectionLabel")
        form.addWidget(chunk_label)
        self._chunk_input = QSpinBox()
        self._chunk_input.setRange(128, 2048)
        self._chunk_input.setSingleStep(64)
        self._chunk_input.setValue(self._settings.chunk_size)
        self._chunk_input.setToolTip("Größe der Text-Blöcke, in die Inhalte aufgeteilt werden")
        form.addWidget(self._chunk_input)

        layout.addWidget(card)

        buttons = QHBoxLayout()
        buttons.addStretch()

        cancel_btn = QPushButton("Abbrechen")
        cancel_btn.setObjectName("secondary")
        cancel_btn.setToolTip("Änderungen verwerfen (Esc)")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        save_btn = QPushButton("Speichern")
        save_btn.setToolTip("Einstellungen in .env speichern")
        save_btn.clicked.connect(self._save)
        buttons.addWidget(save_btn)

        layout.addLayout(buttons)

        self._esc_shortcut = QShortcut(QKeySequence("Esc"), self)
        self._esc_shortcut.activated.connect(self.reject)

    def _save(self) -> None:
        try:
            import os

            env_path = Path(".env")
            lines: list[str] = []
            if env_path.exists():
                lines = env_path.read_text(encoding="utf-8").splitlines()

            updates = {
                "KESSEL_OLLAMA_URL": self._url_input.text().strip(),
                "KESSEL_EMBEDDING_MODEL": self._emb_input.text().strip(),
                "KESSEL_CHAT_MODEL": self._chat_input.text().strip(),
                "KESSEL_CHUNK_SIZE": str(self._chunk_input.value()),
            }

            existing = {}
            for i, line in enumerate(lines):
                if "=" in line and not line.strip().startswith("#"):
                    key, _ = line.split("=", 1)
                    existing[key] = i

            for key, value in updates.items():
                line = f"{key}={value}"
                if key in existing:
                    lines[existing[key]] = line
                else:
                    lines.append(line)

            env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

            for key, value in updates.items():
                os.environ[key] = value

            self.accept()
        except Exception as exc:
            QMessageBox.critical(
                self, "Fehler", f"Einstellungen konnten nicht gespeichert werden: {exc}"
            )


class KesselWindow(QMainWindow):
    """Hauptfenster der Kessel-Desktop-App."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Kessel")
        self.setMinimumSize(1120, 760)
        self.resize(1280, 820)

        self._active_workers: list[Worker] = []
        self._nav_buttons: list[QPushButton] = []
        self._pages: dict[str, QWidget] = {}
        self._dark_mode = True
        self._buckets_data: dict[str, int] = {}
        self._search_result_data: list[Any] = []
        self._typing_indicator: QLabel | None = None

        # Forward declarations for mypy; populated by _build_* methods.
        self._url_input: QLineEdit
        self._add_text: QTextEdit
        self._add_btn: QPushButton
        self._url_btn: QPushButton
        self._file_btn: QPushButton
        self._search_btn: QPushButton
        self._send_btn: QPushButton
        self._refine_btn: QPushButton
        self._add_status: QLabel
        self._add_welcome: QWidget
        self._text_card: QFrame
        self._chat_empty: QWidget
        self._chat_history: QTextEdit
        self._chat_input: QTextEdit
        self._search_count: QLabel
        self._search_empty: QWidget
        self._search_scroll: QScrollArea
        self._search_results_layout: QVBoxLayout
        self._buckets_empty: QWidget
        self._buckets_scroll: QScrollArea
        self._buckets_layout: QVBoxLayout
        self._bucket_filter: QLineEdit
        self._stat_chunks_value: QLabel
        self._stat_buckets_value: QLabel

        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self._main_widget = self._build_main()
        layout.addWidget(self._build_sidebar(), 0)
        layout.addWidget(self._main_widget, 1)

        self._drop_overlay = self._build_drop_overlay()
        self._drop_overlay.setParent(central)
        self._drop_overlay.setGeometry(central.rect())
        self._drop_overlay.hide()

        self.setAcceptDrops(True)
        self._load_chat_history()
        self._select_page("add")
        self._setup_shortcuts()

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_drop_overlay"):
            self._drop_overlay.setGeometry(self.centralWidget().rect())

    def _build_drop_overlay(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("dropOverlay")
        layout = QVBoxLayout(frame)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label = QLabel("⬇ Dateien hier fallen lassen")
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(label)
        return frame

    def _setup_shortcuts(self) -> None:
        page_shortcuts = [
            ("Ctrl+1", "add"),
            ("Ctrl+2", "search"),
            ("Ctrl+3", "buckets"),
            ("Ctrl+4", "chat"),
        ]
        for seq, page in page_shortcuts:
            shortcut = QShortcut(QKeySequence(seq), self)
            shortcut.activated.connect(lambda p=page: self._select_page(p))

        open_shortcut = QShortcut(QKeySequence("Ctrl+O"), self)
        open_shortcut.activated.connect(self._on_ingest_file)

        url_shortcut = QShortcut(QKeySequence("Ctrl+Shift+O"), self)
        url_shortcut.activated.connect(self._focus_url_input)

    def _focus_url_input(self) -> None:
        self._select_page("add")
        self._url_input.setFocus()
        self._url_input.selectAll()

    def _show_toast(self, message: str, kind: str = "info", duration_ms: int = 3000) -> None:
        toast = Toast(self, message, kind=kind, duration_ms=duration_ms)
        toast.adjustSize()
        margin = 24
        x = self.width() - toast.width() - margin
        y = self.height() - toast.height() - margin
        toast.move(x, y)
        toast.show()

    def _build_nav_button(self, key: str, label: str, icon: str, tooltip: str) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName("navButton")
        btn.setCheckable(True)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tooltip)
        btn.setProperty("page_key", key)
        btn.clicked.connect(lambda checked=False, k=key: self._select_page(k))

        layout = QHBoxLayout(btn)
        layout.setContentsMargins(14, 0, 14, 0)
        layout.setSpacing(0)

        icon_label = QLabel(icon)
        icon_label.setObjectName("navIcon")
        icon_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        text_label = QLabel(label)
        text_label.setObjectName("navText")
        text_label.setStyleSheet(
            "background-color: transparent; color: inherit; font-weight: 600; font-size: 14px;"
        )
        text_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        layout.addWidget(icon_label)
        layout.addWidget(text_label)
        layout.addStretch()

        self._nav_buttons.append(btn)
        return btn

    def _build_sidebar(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("sidebarFrame")
        frame.setFixedWidth(240)

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 24, 16, 24)
        layout.setSpacing(6)

        title = QLabel("Kessel")
        title.setObjectName("sidebarTitle")
        subtitle = QLabel("Lokaler Wissens-Topf")
        subtitle.setObjectName("sidebarSubtitle")

        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(36)

        nav_items = [
            ("add", "Hinzufügen", "＋", "Text, Dateien oder URLs hinzufügen (Ctrl+1)"),
            ("search", "Suche", "🔍", "Semantische Suche (Ctrl+2)"),
            ("buckets", "Buckets", "🗂️", "Automatisch erkannte Themen (Ctrl+3)"),
            ("chat", "Chat", "💬", "Mit deinem Wissen chatten (Ctrl+4)"),
        ]

        for key, label, icon, tooltip in nav_items:
            layout.addWidget(self._build_nav_button(key, label, icon, tooltip))

        layout.addStretch()

        self._theme_btn = QPushButton()
        self._theme_btn.setObjectName("navButton")
        self._theme_btn.setCheckable(True)
        self._theme_btn.setChecked(True)
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.setToolTip("Zwischen hellem und dunklem Design wechseln")
        self._theme_btn.clicked.connect(self._toggle_theme)
        theme_layout = QHBoxLayout(self._theme_btn)
        theme_layout.setContentsMargins(14, 0, 14, 0)
        theme_layout.setSpacing(0)
        self._theme_icon = QLabel("🌙")
        self._theme_icon.setObjectName("navIcon")
        self._theme_icon.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._theme_text = QLabel("Dunkles Design")
        self._theme_text.setStyleSheet(
            "background-color: transparent; color: inherit; font-weight: 600; font-size: 14px;"
        )
        self._theme_text.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        theme_layout.addWidget(self._theme_icon)
        theme_layout.addWidget(self._theme_text)
        theme_layout.addStretch()
        layout.addWidget(self._theme_btn)

        settings_btn = self._build_nav_button(
            "settings", "Einstellungen", "⚙️", "Einstellungen öffnen"
        )
        settings_btn.setCheckable(False)
        settings_btn.clicked.disconnect()
        settings_btn.clicked.connect(self._open_settings)
        layout.addWidget(settings_btn)

        return frame

    def _toggle_theme(self) -> None:
        self._dark_mode = not self._dark_mode
        self._theme_btn.setChecked(self._dark_mode)
        self._theme_icon.setText("🌙" if self._dark_mode else "☀️")
        self._theme_text.setText("Dunkles Design" if self._dark_mode else "Helles Design")
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(DARK_STYLESHEET if self._dark_mode else LIGHT_STYLESHEET)

    def _build_main(self) -> QWidget:
        widget = QWidget()
        widget.setObjectName("mainContent")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_header())

        self._stack = QStackedWidget()
        self._stack.setContentsMargins(0, 0, 0, 0)

        self._pages["add"] = self._build_add_page()
        self._pages["search"] = self._build_search_page()
        self._pages["buckets"] = self._build_buckets_page()
        self._pages["chat"] = self._build_chat_page()

        for page in self._pages.values():
            self._stack.addWidget(page)

        layout.addWidget(self._stack, 1)
        return widget

    def _build_header(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("headerFrame")
        frame.setFixedHeight(80)

        layout = QHBoxLayout(frame)
        layout.setContentsMargins(32, 0, 32, 0)
        layout.setSpacing(16)

        self._page_title = QLabel("Hinzufügen")
        self._page_title.setObjectName("headerPageTitle")
        self._page_subtitle = QLabel("Texte, Dateien oder Webseiten in den Kessel werfen")
        self._page_subtitle.setObjectName("headerPageSubtitle")

        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addStretch()
        titles.addWidget(self._page_title)
        titles.addWidget(self._page_subtitle)
        titles.addStretch()

        layout.addLayout(titles)
        layout.addStretch()

        return frame

    def _select_page(self, key: str) -> None:
        titles = {
            "add": ("Hinzufügen", "Texte, Dateien oder Webseiten in den Kessel werfen"),
            "search": ("Suche", "Finde Inhalte nach Bedeutung"),
            "buckets": ("Buckets", "Automatisch erkannte Themen-Eimer"),
            "chat": ("Chat", "Frage deinen gespeicherten Wissensbestand"),
        }
        title, subtitle = titles[key]
        self._page_title.setText(title)
        self._page_subtitle.setText(subtitle)

        index = list(self._pages.keys()).index(key)
        self._stack.setCurrentIndex(index)

        for btn in self._nav_buttons:
            btn.setChecked(False)
        for btn in self._nav_buttons:
            if btn.property("page_key") == key:
                btn.setChecked(True)

        if key == "buckets":
            self._on_refresh_buckets()

    def _wrap_card(self, elevated: bool = False) -> QFrame:
        card = QFrame()
        card.setObjectName("cardElevated" if elevated else "card")
        _add_shadow(card, blur=28, color=(0, 0, 0, 90))
        return card

    def _build_empty_state(
        self,
        icon: str,
        title: str,
        subtitle: str,
        cta_text: str | None = None,
        cta_callback: Any | None = None,
    ) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(12)

        icon_label = QLabel(icon)
        icon_label.setStyleSheet("font-size: 48px; background-color: transparent;")
        icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon_label)

        title_label = QLabel(title)
        title_label.setObjectName("emptyTitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title_label)

        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("emptySubtitle")
        subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle_label.setWordWrap(True)
        layout.addWidget(subtitle_label)

        if cta_text and cta_callback:
            layout.addSpacing(8)
            cta_btn = QPushButton(cta_text)
            cta_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            cta_btn.clicked.connect(cta_callback)
            layout.addWidget(cta_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        return widget

    def _build_add_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(24)

        # Stats row
        stats = QHBoxLayout()
        stats.setSpacing(16)
        self._stat_chunks, self._stat_chunks_value = self._build_metric("Chunks", "—")
        self._stat_buckets, self._stat_buckets_value = self._build_metric("Buckets", "—")
        stats.addWidget(self._stat_chunks)
        stats.addWidget(self._stat_buckets)
        stats.addStretch()
        layout.addLayout(stats)

        self._add_welcome = self._build_empty_state(
            icon="🫙",
            title="Dein Kessel ist noch leer",
            subtitle="Wirf Texte, Dateien oder URLs hinein. Kessel merkt sich alles und sortiert es automatisch.",
            cta_text="Ersten Text hinzufügen",
            cta_callback=lambda: self._add_text.setFocus(),
        )
        self._add_welcome.setVisible(False)
        layout.addWidget(self._add_welcome)

        # Text input
        self._text_card = self._wrap_card()
        card_layout = QVBoxLayout(self._text_card)
        card_layout.setContentsMargins(22, 22, 22, 22)
        card_layout.setSpacing(14)

        label = QLabel("Text hinzufügen")
        label.setObjectName("sectionLabel")
        card_layout.addWidget(label)

        self._add_text = QTextEdit()
        self._add_text.setPlaceholderText(
            "Gedanken, Notizen, Zitate oder Textausschnitte hier einfügen..."
        )
        self._add_text.setMinimumHeight(160)
        self._add_text.setToolTip("Text eingeben und speichern")
        card_layout.addWidget(self._add_text)

        add_btn = QPushButton("In Kessel speichern")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.setToolTip("Text speichern (Ctrl+Enter im Eingabefeld)")
        add_btn.clicked.connect(self._on_add_text)
        card_layout.addWidget(add_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        self._add_btn = add_btn

        layout.addWidget(self._text_card)

        # URL import
        url_card = self._wrap_card()
        url_layout = QVBoxLayout(url_card)
        url_layout.setContentsMargins(22, 22, 22, 22)
        url_layout.setSpacing(14)

        url_label = QLabel("Webseite importieren")
        url_label.setObjectName("sectionLabel")
        url_layout.addWidget(url_label)

        url_hint = QLabel("Füge eine URL ein, um den Inhalt einer Webseite zu speichern.")
        url_hint.setObjectName("hintLabel")
        url_layout.addWidget(url_hint)

        url_input_layout = QHBoxLayout()
        url_input_layout.setSpacing(12)
        self._url_input = QLineEdit()
        self._url_input.setPlaceholderText("https://example.com/artikel")
        self._url_input.setToolTip("URL eingeben und mit Enter importieren")
        self._url_input.returnPressed.connect(self._on_ingest_url)
        url_input_layout.addWidget(self._url_input, 1)

        url_btn = QPushButton("Importieren")
        url_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        url_btn.setToolTip("Webseite importieren")
        url_btn.clicked.connect(self._on_ingest_url)
        url_input_layout.addWidget(url_btn)
        self._url_btn = url_btn

        url_layout.addLayout(url_input_layout)

        layout.addWidget(url_card)

        # File import
        file_card = self._wrap_card()
        file_layout = QVBoxLayout(file_card)
        file_layout.setContentsMargins(22, 22, 22, 22)
        file_layout.setSpacing(14)

        file_label = QLabel("Datei oder Ordner importieren")
        file_label.setObjectName("sectionLabel")
        file_layout.addWidget(file_label)

        hint = QLabel(
            "Unterstützt werden Markdown, Text, Code, PDF, Word und CSV. "
            "Du kannst auch Dateien direkt auf das Fenster ziehen."
        )
        hint.setObjectName("hintLabel")
        file_layout.addWidget(hint)

        file_btn = QPushButton("Datei oder Ordner auswählen")
        file_btn.setObjectName("secondary")
        file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        file_btn.setToolTip("Datei oder Ordner importieren (Ctrl+O)")
        file_btn.clicked.connect(self._on_ingest_file)
        file_layout.addWidget(file_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        self._file_btn = file_btn

        layout.addWidget(file_card)

        self._add_status = QLabel("")
        self._add_status.setObjectName("statusLabel")
        layout.addWidget(self._add_status)

        layout.addStretch()
        self._refresh_stats()
        return page

    def _build_metric(self, label: str, value: str) -> tuple[QFrame, QLabel]:
        card = self._wrap_card()
        card.setFixedWidth(160)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(4)

        value_label = QLabel(value)
        value_label.setObjectName("metricValue")

        name_label = QLabel(label)
        name_label.setObjectName("metricLabel")

        layout.addWidget(value_label)
        layout.addWidget(name_label)
        return card, value_label

    def _build_search_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(20)

        search_card = self._wrap_card()
        search_layout = QHBoxLayout(search_card)
        search_layout.setContentsMargins(18, 18, 18, 18)
        search_layout.setSpacing(14)

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Nach Bedeutung suchen...")
        self._search_input.setToolTip("Suchbegriff eingeben und mit Enter suchen")
        self._search_input.returnPressed.connect(self._on_search)
        search_layout.addWidget(self._search_input, 1)

        self._search_bucket = QLineEdit()
        self._search_bucket.setPlaceholderText("Bucket filtern")
        self._search_bucket.setFixedWidth(180)
        self._search_bucket.setToolTip("Optional auf ein Bucket eingrenzen")
        self._search_bucket.returnPressed.connect(self._on_search)
        search_layout.addWidget(self._search_bucket)

        search_btn = QPushButton("Suchen")
        search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_btn.setToolTip("Suche starten")
        search_btn.clicked.connect(self._on_search)
        search_layout.addWidget(search_btn)
        self._search_btn = search_btn

        layout.addWidget(search_card)

        self._search_count = QLabel("")
        self._search_count.setObjectName("hintLabel")
        layout.addWidget(self._search_count)

        self._search_scroll = QScrollArea()
        self._search_scroll.setWidgetResizable(True)
        self._search_container = QWidget()
        self._search_results_layout = QVBoxLayout(self._search_container)
        self._search_results_layout.setContentsMargins(0, 0, 0, 0)
        self._search_results_layout.setSpacing(12)
        self._search_results_layout.addStretch()
        self._search_scroll.setWidget(self._search_container)
        layout.addWidget(self._search_scroll, 1)

        self._search_empty = self._build_empty_state(
            icon="🔍",
            title="Noch keine Suche",
            subtitle="Gib oben einen Begriff ein. Kessel sucht nach Bedeutung, nicht nur nach Wörtern.",
        )
        layout.addWidget(self._search_empty, 1)

        self._search_scroll.hide()
        return page

    def _build_buckets_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(20)

        header = QHBoxLayout()

        self._bucket_filter = QLineEdit()
        self._bucket_filter.setPlaceholderText("Buckets filtern...")
        self._bucket_filter.setToolTip("Buckets nach Name filtern")
        self._bucket_filter.textChanged.connect(self._on_filter_buckets)
        header.addWidget(self._bucket_filter, 1)
        header.addSpacing(12)

        refine_btn = QPushButton("Mit KI verfeinern")
        refine_btn.setObjectName("secondary")
        refine_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refine_btn.setToolTip("Bucket-Namen mit KI verbessern")
        refine_btn.clicked.connect(self._on_refine_buckets)
        header.addWidget(refine_btn)
        self._refine_btn = refine_btn

        refresh_btn = QPushButton("Aktualisieren")
        refresh_btn.setObjectName("secondary")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.setToolTip("Bucket-Liste neu laden")
        refresh_btn.clicked.connect(self._on_refresh_buckets)
        header.addWidget(refresh_btn)

        layout.addLayout(header)

        self._buckets_scroll = QScrollArea()
        self._buckets_scroll.setWidgetResizable(True)
        self._buckets_container = QWidget()
        self._buckets_layout = QVBoxLayout(self._buckets_container)
        self._buckets_layout.setContentsMargins(0, 0, 0, 0)
        self._buckets_layout.setSpacing(12)
        self._buckets_layout.addStretch()
        self._buckets_scroll.setWidget(self._buckets_container)
        layout.addWidget(self._buckets_scroll, 1)

        self._buckets_empty = self._build_empty_state(
            icon="🗂️",
            title="Noch keine Buckets",
            subtitle="Füge Texte, Dateien oder URLs hinzu. Kessel gruppiert sie automatisch in Themen-Eimer.",
            cta_text="Inhalt hinzufügen",
            cta_callback=lambda: self._select_page("add"),
        )
        layout.addWidget(self._buckets_empty, 1)

        self._buckets_scroll.hide()
        return page

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(20)

        history_card = self._wrap_card(elevated=True)
        history_layout = QVBoxLayout(history_card)
        history_layout.setContentsMargins(18, 18, 18, 18)

        self._chat_history = QTextEdit()
        self._chat_history.setReadOnly(True)
        self._chat_history.setPlaceholderText(
            "Hier erscheint der Chat-Verlauf. Stelle eine Frage zu deinem Kessel-Wissen."
        )
        self._chat_history.setMinimumHeight(400)
        history_layout.addWidget(self._chat_history)

        layout.addWidget(history_card, 1)

        input_layout = QHBoxLayout()
        input_layout.setSpacing(14)

        self._chat_input = QTextEdit()
        self._chat_input.setPlaceholderText(
            "Frage an den Kessel... (Enter sendet, Shift+Enter neue Zeile)"
        )
        self._chat_input.setMaximumHeight(120)
        self._chat_input.setToolTip("Enter sendet, Shift+Enter erzeugt Zeilenumbruch")
        self._chat_input.installEventFilter(self)
        input_layout.addWidget(self._chat_input, 1)

        send_btn = QPushButton("Senden")
        send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        send_btn.setToolTip("Frage absenden")
        send_btn.clicked.connect(self._on_chat)
        input_layout.addWidget(send_btn)
        self._send_btn = send_btn

        layout.addLayout(input_layout)

        clear_btn = QPushButton("Verlauf löschen")
        clear_btn.setObjectName("ghost")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.setToolTip("Chat-Verlauf löschen")
        clear_btn.clicked.connect(self._on_clear_chat)
        layout.addWidget(clear_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        self._chat_empty = self._build_empty_state(
            icon="💬",
            title="Noch keine Fragen",
            subtitle="Stelle eine Frage zu deinem gespeicherten Wissen. Kessel beantwortet sie auf Basis deiner Inhalte.",
        )
        self._chat_empty.setVisible(False)
        layout.addWidget(self._chat_empty)

        return page

    def eventFilter(self, source: Any, event: Any) -> bool:
        if source is self._chat_input and event.type() == event.Type.KeyPress:
            key = event.key()
            modifiers = event.modifiers()
            if key == Qt.Key.Key_Return and not (modifiers & Qt.KeyboardModifier.ShiftModifier):
                self._on_chat()
                return True
        return super().eventFilter(source, event)

    def _load_chat_history(self) -> None:
        self._chat_history.clear()
        messages = get_messages()
        for msg in messages:
            self._append_chat_message(msg["role"], msg["content"])
        self._chat_empty.setVisible(len(messages) == 0)

    def _append_chat_message(self, role: str, content: str) -> None:
        user_color = "#c4b5fd"
        if role == "user":
            html = (
                f"<div style='margin: 16px 0 16px auto; max-width: 80%; padding: 14px 18px; "
                f"background: rgba(139,92,246,0.12); border-radius: 16px 16px 4px 16px; "
                f"color: #fafafa;'>"
                f"<div style='font-size: 12px; font-weight: 700; color: {user_color}; margin-bottom: 6px;'>Du</div>"
                f"{self._markdown_to_html(content)}</div>"
            )
        else:
            sources = self._extract_sources(content)
            source_html = ""
            if sources:
                badges = " ".join(
                    f"<span style='display: inline-block; background: rgba(139,92,246,0.10); "
                    f"color: #c4b5fd; padding: 2px 8px; border-radius: 4px; font-size: 11px; margin-right: 4px;'>"
                    f"{s}</span>"
                    for s in sources[:5]
                )
                source_html = f"<div style='margin-top: 10px;'>{badges}</div>"
            html = (
                f"<div style='margin: 16px 0; max-width: 85%; padding: 14px 18px; "
                f"background: rgba(255,255,255,0.03); border-radius: 16px 16px 16px 4px; "
                f"border: 1px solid rgba(255,255,255,0.06); color: #fafafa;'>"
                f"<div style='font-size: 12px; font-weight: 700; color: #fafafa; margin-bottom: 6px;'>Kessel</div>"
                f"{self._markdown_to_html(content)}"
                f"{source_html}</div>"
            )
        self._chat_history.append(html)
        scrollbar = self._chat_history.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _extract_sources(self, text: str) -> list[str]:
        matches = re.findall(r"\[?Quelle:\s*([^\]\n,]+)", text, flags=re.IGNORECASE)
        sources = [m.strip() for m in matches if m.strip()]
        seen: set[str] = set()
        unique: list[str] = []
        for s in sources:
            if s not in seen:
                seen.add(s)
                unique.append(s)
        return unique

    def _markdown_to_html(self, text: str) -> str:
        md = markdown.Markdown(extensions=["nl2br"])
        html = md.convert(text)
        html = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.IGNORECASE | re.DOTALL)
        return html

    def dragEnterEvent(self, event: Any) -> None:
        if event.mimeData().hasUrls():
            self._drop_overlay.setGeometry(self.centralWidget().rect())
            self._drop_overlay.show()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: Any) -> None:
        self._drop_overlay.hide()

    def dropEvent(self, event: Any) -> None:
        self._drop_overlay.hide()
        urls = event.mimeData().urls()
        for url in urls:
            path = Path(url.toLocalFile())
            if path.exists():
                self._show_toast(f"Importiere {path.name}...", kind="info", duration_ms=2000)
                self._run_worker("ingest", path=path)
        event.acceptProposedAction()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._show_toast("Einstellungen gespeichert", kind="success")

    def _run_worker(self, task: str, **kwargs: Any) -> Worker:
        worker = Worker(task, **kwargs)
        self._active_workers.append(worker)
        worker.finished.connect(lambda result, w=worker: self._cleanup_worker(w, result))
        worker.error.connect(lambda msg, w=worker: self._cleanup_worker_error(w, msg))
        worker.start()
        return worker

    def _cleanup_worker(self, worker: Worker, result: Any) -> None:
        self._active_workers.remove(worker)
        self._handle_result(worker.task, result)
        self._set_loading(worker.task, False)

    def _cleanup_worker_error(self, worker: Worker, message: str) -> None:
        self._active_workers.remove(worker)
        self._set_loading(worker.task, False)
        self._show_toast(message, kind="error", duration_ms=5000)
        self._handle_error(worker.task)

    def _set_loading(self, task: str, loading: bool) -> None:
        if task == "add":
            self._add_btn.setEnabled(not loading)
            self._add_btn.setText("Speichert…" if loading else "In Kessel speichern")
        elif task == "ingest" or task == "ingest_url":
            self._file_btn.setEnabled(not loading)
            self._url_btn.setEnabled(not loading)
        elif task == "search":
            self._search_btn.setEnabled(not loading)
            self._search_btn.setText("Sucht…" if loading else "Suchen")
        elif task == "chat":
            self._send_btn.setEnabled(not loading)
            self._send_btn.setText("Denkt…" if loading else "Senden")
        elif task == "refine_buckets":
            self._refine_btn.setEnabled(not loading)
            self._refine_btn.setText("Verfeinert…" if loading else "Mit KI verfeinern")

    def _handle_result(self, task: str, result: Any) -> None:
        if task == "add" or task == "ingest" or task == "ingest_url":
            self._add_status.setText(f"{result} Chunk(s) gespeichert.")
            self._show_toast(f"{result} Chunk(s) gespeichert", kind="success")
            self._refresh_stats()
        elif task == "search":
            self._search_result_data = result
            self._display_search_results(result)
        elif task == "buckets":
            self._buckets_data = result
            self._display_buckets(result)
        elif task == "refine_buckets":
            self._buckets_data = list_buckets()
            self._display_buckets(self._buckets_data)
            self._show_toast(f"{len(result)} Bucket(s) verfeinert", kind="success")
        elif task == "chat":
            self._remove_typing_indicator()
            self._append_chat_message("assistant", result)
            self._chat_empty.setVisible(False)
        elif task == "stats":
            self._update_stats(result)

    def _handle_error(self, task: str) -> None:
        if task == "chat":
            self._remove_typing_indicator()
            self._chat_history.append(
                "<div style='color: #fca5a5; margin: 12px 0;'>"
                "<b>Fehler:</b> Antwort konnte nicht erzeugt werden.</div>"
            )

    def _show_typing_indicator(self) -> None:
        if self._typing_indicator is not None:
            return
        self._typing_indicator = QLabel("Kessel denkt nach…")
        self._typing_indicator.setObjectName("typingIndicator")
        self._chat_history.append(
            "<div id='typing-indicator' style='margin: 12px 0; color: #71717a; font-style: italic;'>"
            "Kessel denkt nach…</div>"
        )
        scrollbar = self._chat_history.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _remove_typing_indicator(self) -> None:
        if self._typing_indicator is None:
            return
        html = self._chat_history.toHtml()
        html = re.sub(
            r"<div id='typing-indicator'[^>]*>.*?</div>",
            "",
            html,
            flags=re.IGNORECASE | re.DOTALL,
        )
        self._chat_history.setHtml(html)
        self._typing_indicator = None
        scrollbar = self._chat_history.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _refresh_stats(self) -> None:
        self._run_worker("stats")

    def _update_stats(self, stats: dict[str, int]) -> None:
        chunks = stats.get("chunks", 0)
        buckets = stats.get("buckets", 0)
        if hasattr(self, "_stat_chunks_value"):
            self._stat_chunks_value.setText(str(chunks))
        if hasattr(self, "_stat_buckets_value"):
            self._stat_buckets_value.setText(str(buckets))
        if hasattr(self, "_add_welcome") and hasattr(self, "_text_card"):
            is_empty = chunks == 0
            self._add_welcome.setVisible(is_empty)
            self._text_card.setVisible(not is_empty)

    def _on_add_text(self) -> None:
        text = self._add_text.toPlainText().strip()
        if not text:
            return
        self._set_loading("add", True)
        self._add_status.setText("Wird verarbeitet…")
        self._run_worker("add", text=text)
        self._add_text.clear()

    def _on_ingest_url(self) -> None:
        url = self._url_input.text().strip()
        if not url or not is_url(url):
            self._show_toast("Bitte eine gültige URL eingeben", kind="error")
            return
        self._set_loading("ingest_url", True)
        self._add_status.setText("Webseite wird importiert…")
        self._run_worker("ingest_url", url=url)
        self._url_input.clear()

    def _on_ingest_file(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "Datei importieren",
            "",
            "Alle Dateien (*);;Text (*.txt *.md);;PDF (*.pdf);;Word (*.docx *.doc);;CSV (*.csv)",
        )
        if not path_str:
            path_str = QFileDialog.getExistingDirectory(self, "Ordner importieren")
        if not path_str:
            return

        self._set_loading("ingest", True)
        self._add_status.setText("Wird importiert…")
        self._run_worker("ingest", path=Path(path_str))

    def _on_search(self) -> None:
        query = self._search_input.text().strip()
        if not query:
            return
        self._set_loading("search", True)
        bucket = self._search_bucket.text().strip() or None
        self._clear_search_results()
        self._search_empty.setVisible(False)
        self._search_scroll.show()
        self._search_count.setText("Suche läuft…")
        self._run_worker("search", query=query, bucket=bucket)

    def _clear_search_results(self) -> None:
        while self._search_results_layout.count() > 1:
            item = self._search_results_layout.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

    def _on_refresh_buckets(self) -> None:
        self._run_worker("buckets")

    def _on_refine_buckets(self) -> None:
        self._set_loading("refine_buckets", True)
        self._run_worker("refine_buckets")

    def _on_filter_buckets(self, text: str) -> None:
        text = text.strip().lower()
        if not text:
            self._display_buckets(self._buckets_data)
            return
        filtered = {
            name: count for name, count in self._buckets_data.items() if text in name.lower()
        }
        self._display_buckets(filtered)

    def _on_chat(self) -> None:
        question = self._chat_input.toPlainText().strip()
        if not question:
            return
        self._append_chat_message("user", question)
        self._chat_input.clear()
        self._chat_empty.setVisible(False)
        self._set_loading("chat", True)
        self._show_typing_indicator()
        self._run_worker("chat", question=question)

    def _on_clear_chat(self) -> None:
        clear_history()
        self._chat_history.clear()
        self._chat_empty.setVisible(True)
        self._show_toast("Chat-Verlauf gelöscht", kind="info")

    def _display_search_results(self, results: Any) -> None:
        self._clear_search_results()
        self._set_loading("search", False)

        if not results:
            self._search_scroll.hide()
            self._search_empty.setVisible(True)
            self._search_count.setText("")
            return

        self._search_empty.setVisible(False)
        self._search_scroll.show()
        self._search_count.setText(f"{len(results)} Treffer")

        for result in results:
            card = self._build_search_result_card(result)
            self._search_results_layout.insertWidget(self._search_results_layout.count() - 1, card)

    def _build_search_result_card(self, result: Any) -> QFrame:
        card = QFrame()
        card.setObjectName("searchResultCard")

        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        distance = result.distance
        score = max(0.0, 1.0 - distance / 2.0)
        source = result.chunk.source or "Unbekannt"
        bucket = result.chunk.bucket or "-"
        content = result.chunk.content.replace("\n", " ")

        top = QHBoxLayout()
        top.setSpacing(10)

        source_badge = self._build_badge(source, secondary=True)
        top.addWidget(source_badge)

        if bucket != "-":
            bucket_badge = self._build_badge(bucket)
            top.addWidget(bucket_badge)

        top.addStretch()

        score_badge = self._build_badge(f"{score:.2f}")
        top.addWidget(score_badge)
        layout.addLayout(top)

        preview = QLabel(content[:240])
        preview.setObjectName("resultPreview")
        preview.setWordWrap(True)
        layout.addWidget(preview)

        if len(content) > 240:
            expand_btn = QPushButton("Mehr anzeigen")
            expand_btn.setObjectName("expandToggle")
            expand_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            expand_btn.setCheckable(True)

            def toggle(
                checked: bool,
                btn: QPushButton = expand_btn,
                lbl: QLabel = preview,
                full: str = content,
            ) -> None:
                if checked:
                    lbl.setText(full)
                    btn.setText("Weniger anzeigen")
                else:
                    lbl.setText(full[:240])
                    btn.setText("Mehr anzeigen")

            expand_btn.toggled.connect(toggle)
            layout.addWidget(expand_btn)

        return card

    def _build_badge(self, text: str, secondary: bool = False) -> QFrame:
        badge = QFrame()
        badge.setObjectName("badgeSecondary" if secondary else "badge")
        layout = QHBoxLayout(badge)
        layout.setContentsMargins(8, 4, 8, 4)
        label = QLabel(text)
        label.setStyleSheet(
            "background-color: transparent; color: inherit; font-size: 11px; font-weight: 700;"
        )
        layout.addWidget(label)
        return badge

    def _display_buckets(self, buckets: dict[str, int]) -> None:
        # Clear existing widgets except stretch
        while self._buckets_layout.count() > 1:
            item = self._buckets_layout.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

        if not buckets:
            self._buckets_scroll.hide()
            self._buckets_empty.setVisible(True)
            return

        self._buckets_empty.setVisible(False)
        self._buckets_scroll.show()

        sorted_buckets = sorted(buckets.items(), key=lambda x: x[1], reverse=True)
        for name, count in sorted_buckets:
            card = self._build_bucket_card(name, count)
            self._buckets_layout.insertWidget(self._buckets_layout.count() - 1, card)

    def _build_bucket_card(self, name: str, count: int) -> QFrame:
        card = QFrame()
        card.setObjectName("bucketCard")

        layout = QHBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(12)

        icon = QLabel("🗂️")
        icon.setStyleSheet("font-size: 24px; background-color: transparent;")
        layout.addWidget(icon)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)

        name_label = QLabel(name)
        name_label.setObjectName("bucketName")
        text_layout.addWidget(name_label)

        suffix = "Chunk" if count == 1 else "Chunks"
        count_label = QLabel(f"{count} {suffix}")
        count_label.setObjectName("bucketCount")
        text_layout.addWidget(count_label)

        layout.addLayout(text_layout, 1)
        return card


def run_desktop() -> None:
    """Startet die Desktop-Anwendung."""
    app = QApplication(sys.argv)

    font = QFont()
    font.setPointSize(13)
    app.setFont(font)

    app.setStyleSheet(DARK_STYLESHEET)

    window = KesselWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    run_desktop()
