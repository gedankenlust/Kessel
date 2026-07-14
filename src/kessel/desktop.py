"""PySide6-Desktop-Oberfläche für Kessel."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import markdown
from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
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
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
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

# Hallmark · redesign · genre: modern-minimal · theme: custom
# light: paper #fafafa · ink #18181b · accent #4f46e5
# dark: paper #09090b · ink #fafafa · accent #6366f1

LIGHT_STYLESHEET = """
/* Hallmark · redesign · light · genre: modern-minimal */
* { outline: none; }

QMainWindow { background-color: #fafafa; }
QWidget { background-color: transparent; color: #18181b; }

KesselWindow #headerFrame { background-color: #ffffff; border-bottom: 1px solid #e4e4e7; }
KesselWindow #headerTitle { color: #18181b; font-size: 20px; font-weight: 700; letter-spacing: -0.5px; }
KesselWindow #headerSubtitle { color: #71717a; font-size: 13px; font-weight: 400; }

QFrame#card { background-color: #ffffff; border: 1px solid #e4e4e7; border-radius: 12px; }

QTabWidget::pane { border: none; background-color: #fafafa; top: -1px; }
QTabBar::tab { background-color: transparent; color: #71717a; border: none; border-bottom: 2px solid transparent; padding: 14px 24px; margin-right: 4px; font-weight: 500; font-size: 14px; }
QTabBar::tab:selected { color: #4f46e5; border-bottom: 2px solid #4f46e5; }
QTabBar::tab:hover:!selected { color: #3f3f46; }

QPushButton { background-color: #4f46e5; color: #ffffff; border: none; border-radius: 8px; padding: 10px 20px; font-weight: 600; font-size: 13px; }
QPushButton:hover { background-color: #4338ca; }
QPushButton:pressed { background-color: #3730a3; }
QPushButton:disabled { background-color: #e4e4e7; color: #a1a1aa; }
QPushButton#secondary { background-color: #ffffff; color: #3f3f46; border: 1px solid #d4d4d8; }
QPushButton#secondary:hover { background-color: #f4f4f5; border-color: #a1a1aa; }
QPushButton#ghost { background-color: transparent; color: #4f46e5; border: none; }
QPushButton#ghost:hover { background-color: #eef2ff; }

QLineEdit, QTextEdit { background-color: #ffffff; border: 1px solid #e4e4e7; border-radius: 8px; padding: 10px 12px; color: #18181b; font-size: 14px; }
QLineEdit:focus, QTextEdit:focus { border: 1px solid #4f46e5; }
QLineEdit::placeholder, QTextEdit::placeholder { color: #a1a1aa; }

QComboBox { background-color: #ffffff; border: 1px solid #e4e4e7; border-radius: 8px; padding: 8px 12px; min-width: 120px; }
QComboBox:focus { border: 1px solid #4f46e5; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background-color: #ffffff; border: 1px solid #e4e4e7; border-radius: 8px; selection-background-color: #eef2ff; }

QSpinBox { background-color: #ffffff; border: 1px solid #e4e4e7; border-radius: 8px; padding: 8px 12px; }

QTableWidget { background-color: #ffffff; border: 1px solid #e4e4e7; border-radius: 12px; gridline-color: #f4f4f5; selection-background-color: #eef2ff; }
QTableWidget::item { padding: 12px 16px; border-bottom: 1px solid #f4f4f5; color: #18181b; }
QHeaderView::section { background-color: #fafafa; color: #71717a; padding: 12px 16px; border: none; border-bottom: 1px solid #e4e4e7; font-weight: 600; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; }

QListWidget { background-color: #ffffff; border: 1px solid #e4e4e7; border-radius: 12px; padding: 8px; }
QListWidget::item { padding: 14px 16px; border-radius: 8px; color: #3f3f46; font-weight: 500; }
QListWidget::item:hover { background-color: #f4f4f5; }
QListWidget::item:selected { background-color: #eef2ff; color: #4f46e5; }

QLabel { color: #3f3f46; }
QLabel#sectionLabel { color: #18181b; font-size: 13px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
QLabel#hintLabel { color: #71717a; font-size: 12px; }
QLabel#statusLabel { color: #4f46e5; font-size: 13px; font-weight: 500; }
QLabel#emptyLabel { color: #a1a1aa; font-size: 14px; font-style: italic; }
QLabel#sourceLabel { color: #71717a; font-size: 12px; font-style: italic; }

QDialog { background-color: #fafafa; }
QDialog QFrame#card { background-color: #ffffff; }

QScrollArea { border: none; }

QScrollBar:vertical { background: #f4f4f5; width: 8px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #d4d4d8; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: #a1a1aa; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
"""

DARK_STYLESHEET = """
/* Hallmark · redesign · dark · genre: modern-minimal */
* { outline: none; }

QMainWindow { background-color: #09090b; }
QWidget { background-color: transparent; color: #fafafa; }

KesselWindow #headerFrame { background-color: #18181b; border-bottom: 1px solid #27272a; }
KesselWindow #headerTitle { color: #fafafa; font-size: 20px; font-weight: 700; letter-spacing: -0.5px; }
KesselWindow #headerSubtitle { color: #a1a1aa; font-size: 13px; font-weight: 400; }

QFrame#card { background-color: #18181b; border: 1px solid #27272a; border-radius: 12px; }

QTabWidget::pane { border: none; background-color: #09090b; top: -1px; }
QTabBar::tab { background-color: transparent; color: #a1a1aa; border: none; border-bottom: 2px solid transparent; padding: 14px 24px; margin-right: 4px; font-weight: 500; font-size: 14px; }
QTabBar::tab:selected { color: #818cf8; border-bottom: 2px solid #818cf8; }
QTabBar::tab:hover:!selected { color: #d4d4d8; }

QPushButton { background-color: #6366f1; color: #ffffff; border: none; border-radius: 8px; padding: 10px 20px; font-weight: 600; font-size: 13px; }
QPushButton:hover { background-color: #4f46e5; }
QPushButton:pressed { background-color: #4338ca; }
QPushButton:disabled { background-color: #27272a; color: #52525b; }
QPushButton#secondary { background-color: #18181b; color: #d4d4d8; border: 1px solid #3f3f46; }
QPushButton#secondary:hover { background-color: #27272a; border-color: #52525b; }
QPushButton#ghost { background-color: transparent; color: #818cf8; border: none; }
QPushButton#ghost:hover { background-color: #1e1b4b; }

QLineEdit, QTextEdit { background-color: #18181b; border: 1px solid #27272a; border-radius: 8px; padding: 10px 12px; color: #fafafa; font-size: 14px; }
QLineEdit:focus, QTextEdit:focus { border: 1px solid #6366f1; }
QLineEdit::placeholder, QTextEdit::placeholder { color: #71717a; }

QComboBox { background-color: #18181b; border: 1px solid #27272a; border-radius: 8px; padding: 8px 12px; min-width: 120px; color: #fafafa; }
QComboBox:focus { border: 1px solid #6366f1; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox QAbstractItemView { background-color: #18181b; border: 1px solid #27272a; border-radius: 8px; color: #fafafa; selection-background-color: #1e1b4b; }

QSpinBox { background-color: #18181b; border: 1px solid #27272a; border-radius: 8px; padding: 8px 12px; color: #fafafa; }

QTableWidget { background-color: #18181b; border: 1px solid #27272a; border-radius: 12px; gridline-color: #27272a; selection-background-color: #1e1b4b; }
QTableWidget::item { padding: 12px 16px; border-bottom: 1px solid #27272a; color: #fafafa; }
QHeaderView::section { background-color: #09090b; color: #a1a1aa; padding: 12px 16px; border: none; border-bottom: 1px solid #27272a; font-weight: 600; font-size: 12px; text-transform: uppercase; letter-spacing: 0.5px; }

QListWidget { background-color: #18181b; border: 1px solid #27272a; border-radius: 12px; padding: 8px; }
QListWidget::item { padding: 14px 16px; border-radius: 8px; color: #d4d4d8; font-weight: 500; }
QListWidget::item:hover { background-color: #27272a; }
QListWidget::item:selected { background-color: #1e1b4b; color: #818cf8; }

QLabel { color: #d4d4d8; }
QLabel#sectionLabel { color: #fafafa; font-size: 13px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.5px; }
QLabel#hintLabel { color: #a1a1aa; font-size: 12px; }
QLabel#statusLabel { color: #818cf8; font-size: 13px; font-weight: 500; }
QLabel#emptyLabel { color: #71717a; font-size: 14px; font-style: italic; }
QLabel#sourceLabel { color: #a1a1aa; font-size: 12px; font-style: italic; }

QDialog { background-color: #09090b; }
QDialog QFrame#card { background-color: #18181b; }

QScrollArea { border: none; }

QScrollBar:vertical { background: #27272a; width: 8px; border-radius: 4px; }
QScrollBar::handle:vertical { background: #3f3f46; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: #52525b; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
"""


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
        card.setObjectName("card")
        form = QVBoxLayout(card)
        form.setContentsMargins(20, 20, 20, 20)
        form.setSpacing(16)

        # Ollama URL
        url_label = QLabel("Ollama-URL")
        url_label.setObjectName("sectionLabel")
        form.addWidget(url_label)
        self._url_input = QLineEdit(self._settings.ollama_url)
        form.addWidget(self._url_input)

        # Embedding model
        emb_label = QLabel("Embedding-Modell")
        emb_label.setObjectName("sectionLabel")
        form.addWidget(emb_label)
        self._emb_input = QLineEdit(self._settings.embedding_model)
        form.addWidget(self._emb_input)

        # Chat model
        chat_label = QLabel("Chat-Modell")
        chat_label.setObjectName("sectionLabel")
        form.addWidget(chat_label)
        self._chat_input = QLineEdit(self._settings.chat_model)
        form.addWidget(self._chat_input)

        # Chunk size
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

            # Umgebungsvariablen sofort anwenden.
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
        self.setMinimumSize(1000, 700)
        self.resize(1100, 750)

        self._active_workers: list[Worker] = []
        self._dark_mode = False

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_header())
        layout.addWidget(self._build_tabs(), 1)

        # Drag & Drop aktivieren.
        self.setAcceptDrops(True)

        self._load_chat_history()

    def _build_header(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("headerFrame")
        frame.setFixedHeight(64)

        layout = QHBoxLayout(frame)
        layout.setContentsMargins(24, 0, 16, 0)
        layout.setSpacing(8)

        title = QLabel("Kessel")
        title.setObjectName("headerTitle")
        subtitle = QLabel("Lokaler Wissens-Topf")
        subtitle.setObjectName("headerSubtitle")

        left = QVBoxLayout()
        left.setSpacing(0)
        left.addStretch()
        left.addWidget(title)
        left.addWidget(subtitle)
        left.addStretch()

        layout.addLayout(left)
        layout.addStretch()

        settings_btn = QPushButton("Einstellungen")
        settings_btn.setObjectName("ghost")
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.clicked.connect(self._open_settings)
        layout.addWidget(settings_btn)

        theme_btn = QPushButton("Dark Mode")
        theme_btn.setObjectName("ghost")
        theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        theme_btn.clicked.connect(self._toggle_theme)
        self._theme_btn = theme_btn
        layout.addWidget(theme_btn)

        return frame

    def _build_tabs(self) -> QTabWidget:
        tabs = QTabWidget()
        tabs.setDocumentMode(True)
        tabs.addTab(self._build_add_tab(), "Hinzufügen")
        tabs.addTab(self._build_search_tab(), "Suche")
        tabs.addTab(self._build_buckets_tab(), "Buckets")
        tabs.addTab(self._build_chat_tab(), "Chat")

        tabs.currentChanged.connect(self._on_tab_changed)
        self._tabs = tabs
        return tabs

    def _build_add_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(24)

        # Text input card
        text_card = QFrame()
        text_card.setObjectName("card")
        text_layout = QVBoxLayout(text_card)
        text_layout.setContentsMargins(20, 20, 20, 20)
        text_layout.setSpacing(12)

        label = QLabel("Text hinzufügen")
        label.setObjectName("sectionLabel")
        text_layout.addWidget(label)

        self._add_text = QTextEdit()
        self._add_text.setPlaceholderText(
            "Gedanken, Notizen, Zitate oder Textausschnitte hier einfügen..."
        )
        self._add_text.setMinimumHeight(140)
        text_layout.addWidget(self._add_text)

        add_btn = QPushButton("In Kessel speichern")
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._on_add_text)
        text_layout.addWidget(add_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        layout.addWidget(text_card)

        # URL import card
        url_card = QFrame()
        url_card.setObjectName("card")
        url_layout = QVBoxLayout(url_card)
        url_layout.setContentsMargins(20, 20, 20, 20)
        url_layout.setSpacing(12)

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

        # File import card
        file_card = QFrame()
        file_card.setObjectName("card")
        file_layout = QVBoxLayout(file_card)
        file_layout.setContentsMargins(20, 20, 20, 20)
        file_layout.setSpacing(12)

        file_label = QLabel("Datei oder Ordner importieren")
        file_label.setObjectName("sectionLabel")
        file_layout.addWidget(file_label)

        hint = QLabel(
            "Unterstützt werden Markdown, Text, Code, PDF und Word-Dokumente. "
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

        # Status
        self._add_status = QLabel("")
        self._add_status.setObjectName("statusLabel")
        layout.addWidget(self._add_status)

        layout.addStretch()
        return widget

    def _build_search_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # Search bar
        search_card = QFrame()
        search_card.setObjectName("card")
        search_layout = QHBoxLayout(search_card)
        search_layout.setContentsMargins(16, 16, 16, 16)
        search_layout.setSpacing(12)

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Nach Bedeutung suchen...")
        self._search_input.returnPressed.connect(self._on_search)
        search_layout.addWidget(self._search_input, 1)

        self._search_bucket = QLineEdit()
        self._search_bucket.setPlaceholderText("Bucket (optional)")
        self._search_bucket.setFixedWidth(180)
        search_layout.addWidget(self._search_bucket)

        search_btn = QPushButton("Suchen")
        search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        search_btn.clicked.connect(self._on_search)
        search_layout.addWidget(search_btn)

        layout.addWidget(search_card)

        # Results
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
        return widget

    def _build_buckets_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        header = QHBoxLayout()
        label = QLabel("Automatische Buckets")
        label.setObjectName("sectionLabel")
        header.addWidget(label)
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
        return widget

    def _build_chat_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)

        # Chat history
        history_card = QFrame()
        history_card.setObjectName("card")
        history_layout = QVBoxLayout(history_card)
        history_layout.setContentsMargins(16, 16, 16, 16)

        self._chat_history = QTextEdit()
        self._chat_history.setReadOnly(True)
        self._chat_history.setPlaceholderText(
            "Hier erscheint der Chat-Verlauf. Stelle eine Frage zu deinem Kessel-Wissen."
        )
        self._chat_history.setMinimumHeight(360)
        history_layout.addWidget(self._chat_history)

        layout.addWidget(history_card, 1)

        # Input
        input_layout = QHBoxLayout()
        input_layout.setSpacing(12)

        self._chat_input = QLineEdit()
        self._chat_input.setPlaceholderText("Frage an den Kessel...")
        self._chat_input.returnPressed.connect(self._on_chat)
        input_layout.addWidget(self._chat_input, 1)

        send_btn = QPushButton("Senden")
        send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        send_btn.clicked.connect(self._on_chat)
        input_layout.addWidget(send_btn)

        layout.addLayout(input_layout)

        # Clear history
        clear_btn = QPushButton("Verlauf löschen")
        clear_btn.setObjectName("ghost")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._on_clear_chat)
        layout.addWidget(clear_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        return widget

    def _load_chat_history(self) -> None:
        self._chat_history.clear()
        for msg in get_messages():
            self._append_chat_message(msg["role"], msg["content"])

    def _append_chat_message(self, role: str, content: str) -> None:
        user_color = "#818cf8" if self._dark_mode else "#4f46e5"
        if role == "user":
            html = f"<div style='margin: 12px 0;'><b style='color: {user_color};'>Du:</b> {self._markdown_to_html(content)}</div>"
        else:
            html = f"<div style='margin: 12px 0;'><b>Kessel:</b> {self._markdown_to_html(content)}</div>"
        self._chat_history.append(html)

    def _markdown_to_html(self, text: str) -> str:
        md = markdown.Markdown(extensions=["nl2br"])
        html = md.convert(text)
        # Sicherheit: Skript-Tags entfernen.
        html = re.sub(r"<script[^>]*>.*?</script>", "", html, flags=re.IGNORECASE | re.DOTALL)
        return html

    def _on_tab_changed(self, index: int) -> None:
        if index == 2:
            self._on_refresh_buckets()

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
            QMessageBox.information(
                self,
                "Gespeichert",
                "Einstellungen wurden gespeichert. Ein Neustart ist nicht nötig.",
            )

    def _toggle_theme(self) -> None:
        self._dark_mode = not self._dark_mode
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(DARK_STYLESHEET if self._dark_mode else LIGHT_STYLESHEET)
        self._theme_btn.setText("Light Mode" if self._dark_mode else "Dark Mode")
        self._load_chat_history()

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

    def _handle_error(self, task: str) -> None:
        if task == "chat":
            self._chat_history.append("<b>Fehler:</b> Antwort konnte nicht erzeugt werden.<br>")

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
            "Alle Dateien (*);;Text (*.txt *.md);;PDF (*.pdf);;Word (*.docx *.doc)",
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
            self._buckets_list.addItem(f"{name}  ({count} {suffix})")


def run_desktop() -> None:
    """Startet die Desktop-Anwendung."""
    app = QApplication(sys.argv)

    font = QFont()
    font.setPointSize(13)
    app.setFont(font)

    app.setStyleSheet(LIGHT_STYLESHEET)

    window = KesselWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    run_desktop()
