"""PySide6-Desktop-Oberfläche für Kessel — Studio-Dark-Edition."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import markdown
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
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
    border-radius: 8px;
    padding: 12px 16px;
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

/* Header */
KesselWindow #headerFrame {
    background-color: #09090b;
    border-bottom: 1px solid #18181b;
}

KesselWindow #headerPageTitle {
    color: #fafafa;
    font-size: 20px;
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
    border-radius: 14px;
}

QFrame#cardElevated {
    background-color: #15151a;
    border: 1px solid #27272a;
    border-radius: 14px;
}

/* Buttons */
QPushButton {
    background-color: #8b5cf6;
    color: #ffffff;
    border: none;
    border-radius: 8px;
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

/* Tables */
QTableWidget {
    background-color: #15151a;
    border: 1px solid #1f1f23;
    border-radius: 14px;
    gridline-color: #1f1f23;
    selection-background-color: rgba(139, 92, 246, 0.15);
}

QTableWidget::item {
    padding: 14px 16px;
    border-bottom: 1px solid #1f1f23;
    color: #e4e4e7;
}

QHeaderView::section {
    background-color: #15151a;
    color: #71717a;
    padding: 14px 16px;
    border: none;
    border-bottom: 1px solid #27272a;
    border-top-left-radius: 14px;
    border-top-right-radius: 14px;
    font-weight: 700;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.6px;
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
QLabel#hintLabel { color: #71717a; font-size: 12px; }
QLabel#statusLabel { color: #c4b5fd; font-size: 13px; font-weight: 600; }
QLabel#emptyLabel { color: #52525b; font-size: 14px; }
QLabel#sourceLabel { color: #71717a; font-size: 11px; }
QLabel#metricValue { color: #fafafa; font-size: 28px; font-weight: 800; }
QLabel#metricLabel { color: #71717a; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }

QDialog { background-color: #09090b; }

QScrollBar:vertical { background: #18181b; width: 8px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #27272a; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: #3f3f46; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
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
    border-radius: 8px;
    padding: 12px 16px;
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

/* Header */
KesselWindow #headerFrame {
    background-color: #ffffff;
    border-bottom: 1px solid #e4e4e7;
}

KesselWindow #headerPageTitle {
    color: #18181b;
    font-size: 20px;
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
    border-radius: 14px;
}

QFrame#cardElevated {
    background-color: #ffffff;
    border: 1px solid #d4d4d8;
    border-radius: 14px;
}

/* Buttons */
QPushButton {
    background-color: #8b5cf6;
    color: #ffffff;
    border: none;
    border-radius: 8px;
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

/* Tables */
QTableWidget {
    background-color: #ffffff;
    border: 1px solid #e4e4e7;
    border-radius: 14px;
    gridline-color: #e4e4e7;
    selection-background-color: rgba(139, 92, 246, 0.12);
}

QTableWidget::item {
    padding: 14px 16px;
    border-bottom: 1px solid #e4e4e7;
    color: #27272a;
}

QHeaderView::section {
    background-color: #ffffff;
    color: #71717a;
    padding: 14px 16px;
    border: none;
    border-bottom: 1px solid #d4d4d8;
    border-top-left-radius: 14px;
    border-top-right-radius: 14px;
    font-weight: 700;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.6px;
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
QLabel#hintLabel { color: #71717a; font-size: 12px; }
QLabel#statusLabel { color: #7c3aed; font-size: 13px; font-weight: 600; }
QLabel#emptyLabel { color: #a1a1aa; font-size: 14px; }
QLabel#sourceLabel { color: #71717a; font-size: 11px; }
QLabel#metricValue { color: #18181b; font-size: 28px; font-weight: 800; }
QLabel#metricLabel { color: #71717a; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }

QDialog { background-color: #ffffff; }

QScrollBar:vertical { background: #f4f4f5; width: 8px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #d4d4d8; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: #a1a1aa; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
"""


def _add_shadow(
    widget: QFrame, blur: int = 24, color: tuple[int, int, int, int] = (0, 0, 0, 80)
) -> None:
    """Fügt einem Widget einen weichen Drop-Shadow hinzu."""
    effect = QGraphicsDropShadowEffect(widget)
    effect.setBlurRadius(blur)
    effect.setColor(QColor(*color))
    effect.setOffset(0, 8)
    widget.setGraphicsEffect(effect)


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
        form.addWidget(self._url_input)

        emb_label = QLabel("Embedding-Modell")
        emb_label.setObjectName("sectionLabel")
        form.addWidget(emb_label)
        self._emb_input = QLineEdit(self._settings.embedding_model)
        form.addWidget(self._emb_input)

        chat_label = QLabel("Chat-Modell")
        chat_label.setObjectName("sectionLabel")
        form.addWidget(chat_label)
        self._chat_input = QLineEdit(self._settings.chat_model)
        form.addWidget(self._chat_input)

        chunk_label = QLabel("Chunk-Größe")
        chunk_label.setObjectName("sectionLabel")
        form.addWidget(chunk_label)
        self._chunk_input = QSpinBox()
        self._chunk_input.setRange(128, 2048)
        self._chunk_input.setSingleStep(64)
        self._chunk_input.setValue(self._settings.chunk_size)
        form.addWidget(self._chunk_input)

        layout.addWidget(card)

        buttons = QHBoxLayout()
        buttons.addStretch()

        cancel_btn = QPushButton("Abbrechen")
        cancel_btn.setObjectName("secondary")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)

        save_btn = QPushButton("Speichern")
        save_btn.clicked.connect(self._save)
        buttons.addWidget(save_btn)

        layout.addLayout(buttons)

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

        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_sidebar(), 0)
        layout.addWidget(self._build_main(), 1)

        self.setAcceptDrops(True)
        self._load_chat_history()
        self._select_page("add")

    def _build_sidebar(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("sidebarFrame")
        frame.setFixedWidth(240)

        layout = QVBoxLayout(frame)
        layout.setContentsMargins(18, 24, 18, 24)
        layout.setSpacing(8)

        title = QLabel("Kessel")
        title.setObjectName("sidebarTitle")
        subtitle = QLabel("Lokaler Wissens-Topf")
        subtitle.setObjectName("sidebarSubtitle")

        layout.addWidget(title)
        layout.addWidget(subtitle)
        layout.addSpacing(32)

        nav_items = [
            ("add", "Hinzufügen"),
            ("search", "Suche"),
            ("buckets", "Buckets"),
            ("chat", "Chat"),
        ]

        for key, label in nav_items:
            btn = QPushButton(label)
            btn.setObjectName("navButton")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked=False, k=key: self._select_page(k))
            self._nav_buttons.append(btn)
            layout.addWidget(btn)

        layout.addStretch()

        self._theme_btn = QPushButton("🌙  Dunkles Design")
        self._theme_btn.setObjectName("navButton")
        self._theme_btn.setCheckable(True)
        self._theme_btn.setChecked(True)
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.clicked.connect(self._toggle_theme)
        layout.addWidget(self._theme_btn)

        settings_btn = QPushButton("Einstellungen")
        settings_btn.setObjectName("navButton")
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.clicked.connect(self._open_settings)
        layout.addWidget(settings_btn)

        return frame

    def _toggle_theme(self) -> None:
        self._dark_mode = not self._dark_mode
        self._theme_btn.setChecked(self._dark_mode)
        self._theme_btn.setText("🌙  Dunkles Design" if self._dark_mode else "☀️  Helles Design")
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
        frame.setFixedHeight(72)

        layout = QHBoxLayout(frame)
        layout.setContentsMargins(32, 0, 32, 0)
        layout.setSpacing(16)

        self._page_title = QLabel("Hinzufügen")
        self._page_title.setObjectName("headerPageTitle")
        self._page_subtitle = QLabel("Texte, Dateien oder Webseiten in den Kessel werfen")
        self._page_subtitle.setObjectName("headerPageSubtitle")

        titles = QVBoxLayout()
        titles.setSpacing(0)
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
            if btn.text() == title:
                btn.setChecked(True)

        if key == "buckets":
            self._on_refresh_buckets()

    def _wrap_card(self, elevated: bool = False) -> QFrame:
        card = QFrame()
        card.setObjectName("cardElevated" if elevated else "card")
        _add_shadow(card, blur=28, color=(0, 0, 0, 90))
        return card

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

        # Text input
        card = self._wrap_card()
        card_layout = QVBoxLayout(card)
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
        card_layout.addWidget(self._add_text)

        add_btn = QPushButton("In Kessel speichern")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._on_add_text)
        card_layout.addWidget(add_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(card)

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
        self._url_input.returnPressed.connect(self._on_ingest_url)
        url_input_layout.addWidget(self._url_input, 1)

        url_btn = QPushButton("Importieren")
        url_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        url_btn.clicked.connect(self._on_ingest_url)
        url_input_layout.addWidget(url_btn)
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
        file_btn.clicked.connect(self._on_ingest_file)
        file_layout.addWidget(file_btn, alignment=Qt.AlignmentFlag.AlignLeft)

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
        self._search_input.returnPressed.connect(self._on_search)
        search_layout.addWidget(self._search_input, 1)

        self._search_bucket = QLineEdit()
        self._search_bucket.setPlaceholderText("Bucket (optional)")
        self._search_bucket.setFixedWidth(200)
        search_layout.addWidget(self._search_bucket)

        search_btn = QPushButton("Suchen")
        search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_btn.clicked.connect(self._on_search)
        search_layout.addWidget(search_btn)

        layout.addWidget(search_card)

        self._search_results = QTableWidget()
        self._search_results.setColumnCount(4)
        self._search_results.setHorizontalHeaderLabels(["Quelle", "Bucket", "Score", "Inhalt"])
        self._search_results.horizontalHeader().setStretchLastSection(True)
        self._search_results.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents
        )
        self._search_results.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents
        )
        self._search_results.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.ResizeToContents
        )
        self._search_results.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._search_results.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._search_results.setAlternatingRowColors(False)
        self._search_results.verticalHeader().setVisible(False)
        self._search_results.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)

        self._search_empty = QLabel("Noch keine Suche durchgeführt.")
        self._search_empty.setObjectName("emptyLabel")
        self._search_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self._search_results)
        layout.addWidget(self._search_empty)
        return page

    def _build_buckets_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(20)

        header = QHBoxLayout()
        header.addStretch()

        refine_btn = QPushButton("Mit KI verfeinern")
        refine_btn.setObjectName("secondary")
        refine_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refine_btn.clicked.connect(self._on_refine_buckets)
        header.addWidget(refine_btn)

        refresh_btn = QPushButton("Aktualisieren")
        refresh_btn.setObjectName("secondary")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._on_refresh_buckets)
        header.addWidget(refresh_btn)

        layout.addLayout(header)

        self._buckets_list = QListWidget()
        self._buckets_list.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._buckets_empty = QLabel(
            "Noch keine Buckets vorhanden. Füge Texte hinzu, um sie zu sehen."
        )
        self._buckets_empty.setObjectName("emptyLabel")
        self._buckets_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)

        layout.addWidget(self._buckets_list)
        layout.addWidget(self._buckets_empty)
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

        self._chat_input = QLineEdit()
        self._chat_input.setPlaceholderText("Frage an den Kessel...")
        self._chat_input.returnPressed.connect(self._on_chat)
        input_layout.addWidget(self._chat_input, 1)

        send_btn = QPushButton("Senden")
        send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        send_btn.clicked.connect(self._on_chat)
        input_layout.addWidget(send_btn)

        layout.addLayout(input_layout)

        clear_btn = QPushButton("Verlauf löschen")
        clear_btn.setObjectName("ghost")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._on_clear_chat)
        layout.addWidget(clear_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        return page

    def _load_chat_history(self) -> None:
        self._chat_history.clear()
        for msg in get_messages():
            self._append_chat_message(msg["role"], msg["content"])

    def _append_chat_message(self, role: str, content: str) -> None:
        user_color = "#c4b5fd"
        if role == "user":
            html = (
                f"<div style='margin: 14px 0; padding: 12px 16px; "
                f"background: rgba(139,92,246,0.10); border-radius: 12px; "
                f"border-left: 3px solid {user_color};'>"
                f"<b style='color: {user_color};'>Du</b><br>"
                f"{self._markdown_to_html(content)}</div>"
            )
        else:
            html = (
                f"<div style='margin: 14px 0; padding: 12px 16px; '>"
                f"<b style='color: #fafafa;'>Kessel</b><br>"
                f"{self._markdown_to_html(content)}</div>"
            )
        self._chat_history.append(html)

    def _markdown_to_html(self, text: str) -> str:
        md = markdown.Markdown(extensions=["nl2br"])
        html = md.convert(text)
        html = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.IGNORECASE | re.DOTALL)
        return html

    def dragEnterEvent(self, event: Any) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: Any) -> None:
        urls = event.mimeData().urls()
        for url in urls:
            path = Path(url.toLocalFile())
            if path.exists():
                self._add_status.setText(f"Importiere {path.name}...")
                self._run_worker("ingest", path=path)
        event.acceptProposedAction()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            QMessageBox.information(self, "Gespeichert", "Einstellungen wurden gespeichert.")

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

    def _cleanup_worker_error(self, worker: Worker, message: str) -> None:
        self._active_workers.remove(worker)
        QMessageBox.critical(self, "Fehler", message)
        self._handle_error(worker.task)

    def _handle_result(self, task: str, result: Any) -> None:
        if task == "add" or task == "ingest" or task == "ingest_url":
            self._add_status.setText(f"{result} Chunk(s) gespeichert.")
            self._refresh_stats()
        elif task == "search":
            self._display_search_results(result)
        elif task == "buckets":
            self._display_buckets(result)
        elif task == "refine_buckets":
            self._display_buckets(list_buckets())
            QMessageBox.information(
                self, "Buckets verfeinert", f"{len(result)} Bucket(s) umbenannt."
            )
        elif task == "chat":
            self._append_chat_message("assistant", result)
        elif task == "stats":
            self._update_stats(result)

    def _handle_error(self, task: str) -> None:
        if task == "chat":
            self._chat_history.append("<b>Fehler:</b> Antwort konnte nicht erzeugt werden.<br>")

    def _refresh_stats(self) -> None:
        self._run_worker("stats")

    def _update_stats(self, stats: dict[str, int]) -> None:
        if hasattr(self, "_stat_chunks_value"):
            self._stat_chunks_value.setText(str(stats["chunks"]))
        if hasattr(self, "_stat_buckets_value"):
            self._stat_buckets_value.setText(str(stats["buckets"]))

    def _on_add_text(self) -> None:
        text = self._add_text.toPlainText().strip()
        if not text:
            return
        self._add_status.setText("Wird verarbeitet...")
        self._run_worker("add", text=text)
        self._add_text.clear()

    def _on_ingest_url(self) -> None:
        url = self._url_input.text().strip()
        if not url or not is_url(url):
            QMessageBox.warning(self, "Ungültige URL", "Bitte eine gültige URL eingeben.")
            return
        self._add_status.setText("Webseite wird importiert...")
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

        self._add_status.setText("Wird importiert...")
        self._run_worker("ingest", path=Path(path_str))

    def _on_search(self) -> None:
        query = self._search_input.text().strip()
        if not query:
            return
        bucket = self._search_bucket.text().strip() or None
        self._search_results.setRowCount(0)
        self._search_results.setVisible(True)
        self._search_empty.setVisible(False)
        self._search_results.setRowCount(1)
        self._search_results.setItem(0, 0, QTableWidgetItem("Suche läuft..."))
        self._run_worker("search", query=query, bucket=bucket)

    def _on_refresh_buckets(self) -> None:
        self._buckets_list.clear()
        self._run_worker("buckets")

    def _on_refine_buckets(self) -> None:
        self._buckets_list.clear()
        self._buckets_list.addItem("Buckets werden mit KI verfeinert...")
        self._run_worker("refine_buckets")

    def _on_chat(self) -> None:
        question = self._chat_input.text().strip()
        if not question:
            return
        self._append_chat_message("user", question)
        self._chat_input.clear()
        self._run_worker("chat", question=question)

    def _on_clear_chat(self) -> None:
        clear_history()
        self._chat_history.clear()

    def _display_search_results(self, results: Any) -> None:
        self._search_results.setRowCount(0)
        if not results:
            self._search_results.setVisible(False)
            self._search_empty.setVisible(True)
            self._search_empty.setText("Keine Treffer gefunden.")
            return

        self._search_results.setVisible(True)
        self._search_empty.setVisible(False)

        for result in results:
            row = self._search_results.rowCount()
            self._search_results.insertRow(row)
            distance = result.distance
            score = max(0.0, 1.0 - distance / 2.0)
            preview = result.chunk.content.replace("\n", " ")[:200]
            self._search_results.setItem(row, 0, QTableWidgetItem(result.chunk.source))
            self._search_results.setItem(row, 1, QTableWidgetItem(result.chunk.bucket or "-"))
            self._search_results.setItem(row, 2, QTableWidgetItem(f"{score:.2f}"))
            self._search_results.setItem(row, 3, QTableWidgetItem(preview))

    def _display_buckets(self, buckets: dict[str, int]) -> None:
        self._buckets_list.clear()
        if not buckets:
            self._buckets_list.setVisible(False)
            self._buckets_empty.setVisible(True)
            return

        self._buckets_list.setVisible(True)
        self._buckets_empty.setVisible(False)

        for name, count in buckets.items():
            suffix = "Chunk" if count == 1 else "Chunks"
            self._buckets_list.addItem(f"{name}    ·    {count} {suffix}")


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
