"""PySide6 desktop UI for Kessel — clean, i18n-ready, icon-driven."""

from __future__ import annotations

import html
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlparse

import markdown
import ollama
from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPropertyAnimation,
    QRectF,
    QSettings,
    QSize,
    Qt,
    QThread,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from kessel import theme
from kessel.buckets import assign_buckets, list_buckets, refine_all_bucket_names
from kessel.chat_history import clear_history, get_messages
from kessel.config import get_settings, load_config, reset_settings, save_config
from kessel.embeddings import EmbeddingClient, EmbeddingError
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
from kessel.health import check_ollama_health
from kessel.i18n import current_language, set_language, t
from kessel.ingest import (
    EXTRACTORS,
    ingest_file,
    ingest_text,
    ingest_url,
    is_url,
)
from kessel.omnibox import OmniboxDialog
from kessel.rag import ChatError, chat_stream, general_chat
from kessel.search import search
from kessel.store import DocumentStore

if getattr(sys, "frozen", False):
    _BUNDLE_ROOT = Path(cast(Any, sys)._MEIPASS)
    _ICON_DIR = _BUNDLE_ROOT / "kessel" / "icons"
    _APP_ICON_DIR = _BUNDLE_ROOT / "kessel" / "app_icons"
else:
    _ICON_DIR = Path(__file__).parent / "icons"
    _APP_ICON_DIR = Path(__file__).resolve().parents[2] / "assets" / "app_icons"

_APP_ICON_PATH = _APP_ICON_DIR / "macos-default.png"


def _prefers_reduced_motion() -> bool:
    """Honor accessibility requests to minimize animation."""
    return os.environ.get("KESSEL_REDUCED_MOTION", "").lower() in ("1", "true", "yes")


# Locked motion seed: Spring — responsive, never blocking.
_SPRING = QEasingCurve.Type.OutBack


# Designsystem v2: Tokens & Stylesheet kommen aus kessel.theme (design-system/tokens.json).
_LIGHT = theme.LIGHT
_DARK = theme.DARK
_stylesheet = theme.stylesheet

_THEME_MODES = ("system", "light", "dark")


def _system_prefers_dark() -> bool:
    """Return the current Qt/macOS system color-scheme preference."""
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return False
    return app.styleHints().colorScheme() == Qt.ColorScheme.Dark


def _dark_for_theme_mode(mode: str) -> bool:
    """Resolve a persisted theme mode to an effective dark-mode boolean."""
    if mode == "dark":
        return True
    if mode == "light":
        return False
    return _system_prefers_dark()


def _recolor_svg(name: str, color: str) -> bytes:
    """SVG-Icon laden und currentColor durch die Zielfarbe ersetzen."""
    data = (_ICON_DIR / f"{name}.svg").read_bytes()
    return data.replace(b"currentColor", color.encode("utf-8"))


def _icon(name: str, size: int = 20, color: str | None = None) -> QSvgWidget:
    """Load an SVG icon from the bundled icon set, optionally recolored."""
    data = (_ICON_DIR / f"{name}.svg").read_bytes()
    svg = QSvgWidget()
    svg.load(_recolor_svg(name, color) if color is not None else data)
    svg.setFixedSize(size, size)
    svg.setObjectName("navIcon")
    return svg


def _qicon(name: str, normal: str, active: str, size: int = 20) -> QIcon:
    """Recolored QIcon: `normal` im Off-, `active` im On-/Selected-Zustand."""
    icon = QIcon()
    states = (
        (normal, QIcon.Mode.Normal, QIcon.State.Off),
        (active, QIcon.Mode.Normal, QIcon.State.On),
        (active, QIcon.Mode.Selected, QIcon.State.Off),
        (active, QIcon.Mode.Active, QIcon.State.Off),
    )
    for color, mode, state in states:
        renderer = QSvgRenderer(_recolor_svg(name, color))
        pixmap = QPixmap(size * 2, size * 2)
        pixmap.setDevicePixelRatio(2)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        icon.addPixmap(pixmap, mode, state)
    return icon


def _cta(button: QPushButton, text: str) -> None:
    """Primary/Secondary-Button: uppercase + gesperrt (DESIGN.md §5)."""
    button.setText(text.upper())
    theme.set_tracking(button, theme.TRACK_LABEL)


class Toast(QWidget):
    """Short auto-dismissing status message."""

    def __init__(
        self,
        parent: QWidget,
        message: str,
        kind: str = "info",
        duration_ms: int = 3000,
        dark: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setObjectName(f"toast{kind.capitalize()}")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 10, 10)
        layout.setSpacing(10)

        self._label = QLabel(message)
        self._label.setObjectName(f"toastText{kind.capitalize()}")
        self._label.setWordWrap(True)
        layout.addWidget(self._label)

        close_btn = QPushButton("×")
        close_btn.setObjectName("ghost")
        close_btn.setFixedSize(24, 24)
        close_btn.setToolTip(t("toast.close"))
        close_btn.setAccessibleName(t("toast.close"))
        close_btn.clicked.connect(self.hide)
        layout.addWidget(close_btn)

        theme.add_overlay_shadow(self, dark=dark)
        self.setMaximumWidth(360)
        self.adjustSize()

        QTimer.singleShot(duration_ms, self._fade_out)

    def _fade_out(self) -> None:
        if _prefers_reduced_motion():
            self.deleteLater()
            return
        self._animation = QPropertyAnimation(self, b"windowOpacity")
        self._animation.setDuration(400)
        self._animation.setStartValue(1.0)
        self._animation.setEndValue(0.0)
        self._animation.setEasingCurve(_SPRING)
        self._animation.finished.connect(self.deleteLater)
        self._animation.start()


class Worker(QThread):
    """Background worker for blocking operations."""

    finished = Signal(object)
    error = Signal(str)
    progress = Signal(str)

    # Serialize concurrent write access to ChromaDB to avoid corruption.
    _store_lock = threading.Lock()

    def __init__(self, task: str, **kwargs: Any) -> None:
        super().__init__()
        self.task = task
        self.kwargs = kwargs
        self._store = DocumentStore()
        self._embedder = EmbeddingClient()

    def run(self) -> None:
        try:
            with Worker._store_lock:
                result = self._execute()
            self.finished.emit(result)
        except (EmbeddingError, ChatError) as exc:
            self.error.emit(str(exc))
        except Exception as exc:
            self.error.emit(t("worker.error", error=str(exc)))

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
            files = [path] if path.is_file() else sorted(p for p in path.rglob("*") if p.is_file())
            all_chunks: list[Any] = []
            skipped = 0
            errors: list[str] = []
            for index, file_path in enumerate(files, start=1):
                if not any(ex.can_handle(file_path) for ex in EXTRACTORS):
                    skipped += 1
                    continue
                self.progress.emit(f"({index}/{len(files)}) {file_path.name}")
                try:
                    all_chunks.extend(ingest_file(file_path))
                except Exception as exc:
                    errors.append(f"{file_path.name}: {exc}")
            if not all_chunks:
                return 0, skipped, errors
            embeddings = self._embedder.embed_batch([c.content for c in all_chunks])
            buckets = assign_buckets(
                all_chunks, embeddings, store=self._store, embedder=self._embedder
            )
            count = len(self._store.add(all_chunks, embeddings, buckets=buckets))
            return count, skipped, errors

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

        if self.task == "map":
            return self._store.bucket_counts()

        if self.task == "refine_buckets":
            return refine_all_bucket_names(self._store)

        if self.task == "chat":
            question: str = self.kwargs["question"]
            streamer = chat_stream(question, store=self._store, embedder=self._embedder)
            for token in streamer:
                self.progress.emit(token)
            return streamer.full_answer

        if self.task == "chat_general":
            question = self.kwargs["question"]
            return general_chat(question)

        if self.task == "stats":
            return {
                "chunks": self._store.count(),
                "buckets": len(list_buckets(self._store)),
            }

        if self.task == "health_check":
            return check_ollama_health()

        if self.task == "pull_models":
            models: list[str] = self.kwargs["models"]
            client = ollama.Client(host=get_settings().ollama_url)
            for model in models:
                try:
                    client.pull(model)
                except Exception as exc:
                    raise EmbeddingError(f"Could not pull model {model}: {exc}") from exc
            return models

        if self.task == "library":
            sources = self._store.list_sources()
            return [(source, self._store.count_source(source)) for source in sources]

        if self.task == "reingest":
            source: str = self.kwargs["source"]
            self._store.delete_source(source)
            path = Path(source)
            if path.exists():
                chunks = ingest_file(path)
            elif is_url(source):
                chunks = ingest_url(source)
            else:
                return 0
            if not chunks:
                return 0
            embeddings = self._embedder.embed_batch([c.content for c in chunks])
            buckets = assign_buckets(chunks, embeddings, store=self._store, embedder=self._embedder)
            return len(self._store.add(chunks, embeddings, buckets=buckets))

        return None


class SettingsDialog(QDialog):
    """Kessel settings dialog."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("settings.title"))
        self.setMinimumWidth(460)
        self._settings = get_settings()
        self._ollama_url_input: QLineEdit
        self._embedding_model_input: QLineEdit
        self._chat_model_input: QLineEdit
        self._chunk_input: QSpinBox
        self._language_input: QComboBox
        self._data_cleared = False
        self._build_ui()

    def _build_ui(self) -> None:
        is_dark = self.palette().color(self.palette().ColorRole.Window).lightness() < 128
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        card = QFrame()
        card.setObjectName("cardElevated")
        form = QVBoxLayout(card)
        form.setContentsMargins(20, 20, 20, 20)
        form.setSpacing(14)

        fields = [
            ("settings.ollama_url", self._settings.ollama_url, "ollama_url"),
            ("settings.embedding_model", self._settings.embedding_model, "embedding_model"),
            ("settings.chat_model", self._settings.chat_model, "chat_model"),
        ]
        for label_key, value, attr in fields:
            label = QLabel(t(label_key))
            label.setObjectName("hintLabel")
            form.addWidget(label)
            line = QLineEdit(value)
            setattr(self, f"_{attr}_input", line)
            form.addWidget(line)

        self._ollama_warning = QLabel("")
        self._ollama_warning.setWordWrap(True)
        c = _DARK if is_dark else _LIGHT
        self._ollama_warning.setStyleSheet(f"color: {c['error']}; font-size: 12px;")
        self._ollama_warning.hide()
        form.addWidget(self._ollama_warning)
        self._ollama_url_input.textChanged.connect(self._update_ollama_warning)
        self._update_ollama_warning(self._ollama_url_input.text())

        data_label = QLabel(t("settings.data_folder"))
        data_label.setObjectName("hintLabel")
        form.addWidget(data_label)
        data_row = QHBoxLayout()
        data_row.setSpacing(10)
        data_path = QLabel(str(self._settings.data_dir))
        data_path.setObjectName("hintLabel")
        data_path.setWordWrap(True)
        data_row.addWidget(data_path, 1)
        open_data_btn = QPushButton()
        _cta(open_data_btn, t("settings.open_data_folder"))
        open_data_btn.setObjectName("secondary")
        open_data_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_data_btn.clicked.connect(self._open_data_folder)
        data_row.addWidget(open_data_btn)
        form.addLayout(data_row)

        chunk_label = QLabel(t("settings.chunk_size"))
        chunk_label.setObjectName("hintLabel")
        form.addWidget(chunk_label)
        self._chunk_input = QSpinBox()
        self._chunk_input.setRange(128, 2048)
        self._chunk_input.setSingleStep(64)
        self._chunk_input.setValue(self._settings.chunk_size)
        form.addWidget(self._chunk_input)
        chunk_hint = QLabel(t("settings.chunk_size_hint"))
        chunk_hint.setObjectName("hintLabel")
        chunk_hint.setWordWrap(True)
        form.addWidget(chunk_hint)

        lang_label = QLabel(t("settings.language"))
        lang_label.setObjectName("hintLabel")
        form.addWidget(lang_label)
        self._language_input = QComboBox()
        self._language_input.addItem("English", "en")
        self._language_input.addItem("Deutsch", "de")
        current_lang = current_language()
        index = self._language_input.findData(current_lang)
        if index >= 0:
            self._language_input.setCurrentIndex(index)
        form.addWidget(self._language_input)

        layout.addWidget(card)

        danger = QFrame()
        danger.setObjectName("dangerCard")
        danger_layout = QVBoxLayout(danger)
        danger_layout.setContentsMargins(20, 20, 20, 20)
        danger_layout.setSpacing(12)
        danger_title = QLabel(t("settings.danger_zone").upper())
        danger_title.setObjectName("dangerTitle")
        theme.set_tracking(danger_title, theme.TRACK_LABEL)
        danger_layout.addWidget(danger_title)
        danger_hint = QLabel(t("settings.clear_confirm"))
        danger_hint.setObjectName("hintLabel")
        danger_hint.setWordWrap(True)
        danger_layout.addWidget(danger_hint)
        clear_btn = QPushButton()
        _cta(clear_btn, t("settings.clear_all"))
        clear_btn.setObjectName("dangerButton")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._clear_all_data)
        danger_layout.addWidget(clear_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(danger)

        buttons = QHBoxLayout()
        buttons.addStretch()
        cancel_btn = QPushButton()
        _cta(cancel_btn, t("settings.cancel"))
        cancel_btn.setObjectName("secondary")
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)
        save_btn = QPushButton()
        _cta(save_btn, t("settings.save"))
        save_btn.clicked.connect(self._save)
        buttons.addWidget(save_btn)
        layout.addLayout(buttons)

        self._esc_shortcut = QShortcut(QKeySequence("Esc"), self)
        self._esc_shortcut.activated.connect(self.reject)

    def _save(self) -> None:
        try:
            language = self._language_input.currentData()
            self._settings.ollama_url = self._ollama_url_input.text().strip()
            self._settings.embedding_model = self._embedding_model_input.text().strip()
            self._settings.chat_model = self._chat_model_input.text().strip()
            self._settings.chunk_size = self._chunk_input.value()

            save_config(self._settings, language=language)
            set_language(language)
            reset_settings()
            # Reload the global settings object so callers see the new values immediately.
            self._settings = get_settings()
            self.accept()
        except Exception as exc:
            QMessageBox.critical(self, t("dialog.error"), t("settings.save_error", error=str(exc)))

    def _update_ollama_warning(self, text: str) -> None:
        parsed = urlparse(text)
        host = (parsed.hostname or "").lower()
        if host not in ("localhost", "127.0.0.1"):
            self._ollama_warning.setText(t("settings.remote_ollama_warning"))
            self._ollama_warning.show()
        else:
            self._ollama_warning.hide()

    def _open_data_folder(self) -> None:
        self._settings.ensure_dirs()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._settings.data_dir)))

    def _clear_all_data(self) -> None:
        reply = QMessageBox.question(
            self,
            t("settings.danger_zone"),
            t("settings.clear_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            DocumentStore().reset()
            clear_history()
            self._data_cleared = True
        except Exception as exc:
            QMessageBox.critical(self, t("dialog.error"), t("settings.clear_error", error=str(exc)))

    def data_was_cleared(self) -> bool:
        return self._data_cleared


class AudioTranscriber(QThread):
    finished_transcription = Signal(str)
    error = Signal(str)

    def __init__(self, audio_data: Any) -> None:
        super().__init__()
        self.audio_data = audio_data

    def run(self) -> None:
        try:
            from kessel.audio import transcribe_audio

            text = transcribe_audio(self.audio_data)
            self.finished_transcription.emit(text)
        except Exception as exc:
            self.error.emit(str(exc))


class KesselWindow(QMainWindow):
    """Main window of the Kessel desktop app."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(t("app.title"))
        self.setMinimumSize(1080, 720)

        self._settings = QSettings("kessel", "Kessel")
        self._active_workers: list[Worker] = []
        self._nav_buttons: list[QPushButton] = []
        self._pages: dict[str, QWidget] = {}
        saved_theme_mode = str(self._settings.value("theme_mode", "system"))
        self._theme_mode = saved_theme_mode if saved_theme_mode in _THEME_MODES else "system"
        self._dark_mode = _dark_for_theme_mode(self._theme_mode)
        self._chat_busy = False
        self._topics_data: dict[str, int] = {}
        self._search_result_data: list[Any] = []
        self._typing_indicator_row: QHBoxLayout | None = None
        self._streaming_bubble: QFrame | None = None
        self._streaming_label: QLabel | None = None
        self._streaming_text: str = ""
        self._last_page = str(self._settings.value("last_page", "add"))

        self._restore_geometry()

        # Forward declarations for mypy.
        self._url_input: QLineEdit
        self._add_text: QTextEdit
        self._add_btn: QPushButton
        self._add_spinner: QFrame
        self._add_status: QLabel
        self._url_btn: QPushButton
        self._file_btn: QPushButton
        self._search_btn: QPushButton
        self._send_btn: QPushButton
        self._refine_btn: QPushButton
        self._map_refresh_btn: QPushButton
        self._add_welcome: QWidget
        self._text_card: QFrame
        self._chat_empty: QWidget
        self._chat_history_scroll: QScrollArea
        self._chat_history_layout: QVBoxLayout
        self._chat_input: QTextEdit
        self._chat_history_card: QFrame
        self._chat_clear_btn: QPushButton
        self._search_count: QLabel
        self._search_empty: QWidget
        self._search_scroll: QScrollArea
        self._search_results_layout: QVBoxLayout
        self._search_bucket: QComboBox
        self._topics_empty: QWidget
        self._topics_scroll: QScrollArea
        self._topics_layout: QVBoxLayout
        self._topic_filter: QLineEdit
        self._topics_spinner: QFrame
        self._topics_status: QLabel
        self._library_empty: QWidget
        self._library_scroll: QScrollArea
        self._library_container: QWidget
        self._library_layout: QVBoxLayout
        self._library_refresh_btn: QPushButton
        self._library_spinner: QFrame
        self._library_status: QLabel
        self._map_spinner: QFrame
        self._map_status: QLabel
        self._stat_entries_value: QLabel
        self._stat_topics_value: QLabel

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
        start_page = self._last_page if self._last_page in self._pages else "add"
        self._select_page(start_page)
        self._setup_shortcuts()

        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.styleHints().colorSchemeChanged.connect(self._on_system_color_scheme_changed)

        # Check Ollama/model availability after the UI is visible.
        QTimer.singleShot(500, self._run_health_check)

    def _run_health_check(self) -> None:
        self._run_worker("health_check")

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_drop_overlay"):
            self._drop_overlay.setGeometry(self.centralWidget().rect())

    def _restore_geometry(self) -> None:
        saved = self._settings.value("geometry")
        if isinstance(saved, bytes):
            self.restoreGeometry(saved)
        else:
            self.resize(1240, 800)

    def closeEvent(self, event: Any) -> None:
        self._settings.setValue("geometry", self.saveGeometry())
        self._settings.setValue("theme_mode", self._theme_mode)
        self._settings.setValue("last_page", self._last_page)
        super().closeEvent(event)

    def _build_drop_overlay(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("dropOverlay")
        layout = QVBoxLayout(frame)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label = QLabel(t("drop.here"))
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(label)
        return frame

    def _setup_shortcuts(self) -> None:
        for seq, page in [
            ("Ctrl+1", "add"),
            ("Ctrl+2", "search"),
            ("Ctrl+3", "topics"),
            ("Ctrl+4", "map"),
            ("Ctrl+5", "library"),
            ("Ctrl+6", "chat"),
        ]:
            shortcut = QShortcut(QKeySequence(seq), self)
            shortcut.activated.connect(lambda p=page: self._select_page(p))
        QShortcut(QKeySequence("Ctrl+O"), self).activated.connect(self._on_ingest_file)
        QShortcut(QKeySequence("Ctrl+Shift+O"), self).activated.connect(self._focus_url_input)
        QShortcut(QKeySequence("Ctrl+K"), self).activated.connect(self._open_omnibox)

    def _retranslate_ui(self) -> None:
        """Refresh visible UI texts after a language switch without restart."""
        self.setWindowTitle(t("app.title"))
        self._select_page(self._last_page)

        for btn in self._nav_buttons:
            page_key = btn.property("page_key")
            if btn.objectName() == "navButton" and page_key in {
                "add",
                "search",
                "topics",
                "map",
                "library",
                "chat",
            }:
                btn.setText(t(f"nav.{page_key}"))

        self._add_text.setPlaceholderText(t("add.placeholder"))
        self._url_input.setPlaceholderText(t("url.placeholder"))
        self._file_btn.setText(t("file.choose").upper())
        self._search_input.setPlaceholderText(t("search.placeholder"))
        self._search_btn.setText(t("search.button").upper())
        self._topic_filter.setPlaceholderText(t("topics.placeholder"))
        self._refine_btn.setText(t("topics.refine").upper())
        self._library_refresh_btn.setText(t("library.refresh").upper())
        self._chat_input.setPlaceholderText(t("chat.placeholder"))
        self._send_btn.setText(t("chat.send").upper())
        self._update_theme_action()
        self._settings_btn.setText(t("nav.settings"))
        self._settings_btn.setToolTip(t("nav.settings"))

    def _focus_url_input(self) -> None:
        self._select_page("add")
        self._url_input.setFocus()

    def _open_omnibox(self) -> None:
        dialog = OmniboxDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        action = dialog.action()
        if action is None:
            return
        kind, payload = action
        if kind == "ingest_url":
            self._select_page("add")
            self._url_input.setText(payload)
            self._on_ingest_url()
        elif kind == "search":
            self._select_page("search")
            self._search_input.setText(payload)
            self._on_search()
        elif kind == "chat":
            self._select_page("chat")
            self._chat_input.setText(payload)
            self._on_chat()
        self._url_input.selectAll()

    def _show_toast(self, message: str, kind: str = "info", duration_ms: int = 3000) -> None:
        toast = Toast(self, message, kind=kind, duration_ms=duration_ms, dark=self._dark_mode)
        toast.adjustSize()
        margin = 24
        x = self.width() - toast.width() - margin
        y = self.height() - toast.height() - margin
        toast.move(x, y)
        toast.show()

    def _build_nav_button(self, key: str, icon_name: str, label: str, tooltip: str) -> QPushButton:
        btn = QPushButton(label)
        btn.setObjectName("navButton")
        btn.setCheckable(True)
        btn.setFixedHeight(44)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.setToolTip(tooltip)
        btn.setProperty("page_key", key)
        # Sidebar ist immer Tinte → Iconfarben sind theme-unabhängig.
        btn.setIcon(_qicon(icon_name, theme.LIGHT["railIcon"], theme.LIGHT["railText"]))
        btn.setIconSize(QSize(18, 18))
        btn.clicked.connect(lambda checked=False, k=key: self._select_page(k))
        self._nav_buttons.append(btn)
        return btn

    def _build_sidebar(self) -> QWidget:
        """Navigation: eine einzige Tinte-Sidebar — Icon und Label je Zeile zusammen."""
        sidebar = QFrame()
        sidebar.setObjectName("sidebarFrame")
        sidebar.setFixedWidth(224)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 22, 0, 14)
        layout.setSpacing(0)

        # Kopf: eigenständige In-App-Kesselmarke und Titel zusammen.
        # Logo-Höhe = Oberkante Titel bis Unterkante Tagline (~36 px).
        header = QWidget()
        header.setFixedHeight(40)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(18, 0, 18, 0)
        header_layout.setSpacing(10)
        self._sidebar_logo = _icon("logo_app", 36, theme.LIGHT["railText"])
        self._sidebar_logo.setAccessibleName(t("app.title"))
        header_layout.addWidget(self._sidebar_logo, alignment=Qt.AlignmentFlag.AlignVCenter)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        title = QLabel(t("app.title"))
        title.setObjectName("sidebarTitle")
        subtitle = QLabel(t("app.tagline"))
        subtitle.setObjectName("sidebarSubtitle")
        title_col.addWidget(title)
        title_col.addWidget(subtitle)
        header_layout.addLayout(title_col)
        header_layout.addStretch()
        layout.addWidget(header)
        layout.addSpacing(14)

        rule = QFrame()
        rule.setObjectName("sidebarRule")
        rule.setFixedHeight(1)
        layout.addWidget(rule)
        layout.addSpacing(14)

        nav_items = [
            ("add", "add", t("nav.add"), "Wissen erweitern: Füge hier neue Texte, Webseiten oder Dateien zu Kessel hinzu (Strg+1)"),
            ("search", "search", t("nav.search"), "Wissen abrufen: Finde gezielt Informationen in all deinen Dokumenten (Strg+2)"),
            ("topics", "topics", t("nav.topics"), "Themen-Übersicht: Deine Dokumente automatisch sortiert nach Themengebieten (Strg+3)"),
            ("map", "map", t("nav.map"), "Wissenslandkarte: Entdecke verborgene Zusammenhänge und navigiere visuell durch deine Themen (Strg+4)"),
            ("library", "document", t("nav.library"), "Bibliothek: Verwalte, lese und lösche all deine gespeicherten Dokumente (Strg+5)"),
            ("chat", "chat", t("nav.chat"), "Mit Wissen chatten: Stelle Fragen an Kessel und diskutiere über deine Dokumente (Strg+6)"),
        ]
        for key, icon_name, label, tooltip in nav_items:
            layout.addWidget(self._build_nav_button(key, icon_name, label, tooltip))
        layout.addStretch()

        self._theme_btn = QPushButton(t("nav.toggle_theme"))
        self._theme_btn.setObjectName("navAction")
        self._theme_btn.setFixedHeight(44)
        self._theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_btn.setIconSize(QSize(18, 18))
        self._theme_btn.clicked.connect(self._toggle_theme)
        self._update_theme_action()
        layout.addWidget(self._theme_btn)

        settings_btn = QPushButton(t("nav.settings"))
        settings_btn.setObjectName("navAction")
        settings_btn.setFixedHeight(44)
        settings_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        settings_btn.setToolTip(t("nav.settings"))
        settings_btn.setIcon(
            _qicon("settings", theme.LIGHT["railIcon"], theme.LIGHT["railText"])
        )
        settings_btn.setIconSize(QSize(18, 18))
        settings_btn.clicked.connect(self._open_settings)
        layout.addWidget(settings_btn)
        self._settings_btn = settings_btn
        return sidebar

    def _toggle_theme(self) -> None:
        current_index = _THEME_MODES.index(self._theme_mode)
        self._theme_mode = _THEME_MODES[(current_index + 1) % len(_THEME_MODES)]
        self._settings.setValue("theme_mode", self._theme_mode)
        self._apply_theme(_dark_for_theme_mode(self._theme_mode))

    def _update_theme_action(self) -> None:
        """Keep the theme action label, tooltip and icon in sync."""
        if not hasattr(self, "_theme_btn"):
            return
        label = t(f"nav.theme_{self._theme_mode}")
        self._theme_btn.setText(label)
        self._theme_btn.setToolTip(t("nav.theme_cycle", mode=label))
        self._theme_btn.setAccessibleName(label)
        self._theme_btn.setIcon(
            _qicon(
                "moon" if self._dark_mode else "sun",
                theme.LIGHT["railIcon"],
                theme.LIGHT["railText"],
            )
        )

    def _on_system_color_scheme_changed(self, _scheme: Qt.ColorScheme) -> None:
        """React to macOS appearance changes while the app is running."""
        if self._theme_mode == "system":
            self._apply_theme(_system_prefers_dark())

    def _apply_theme(self, dark: bool) -> None:
        """Apply one effective theme and refresh theme-dependent artwork."""
        self._dark_mode = dark
        self._update_theme_action()
        # Mic-Icon nutzt Theme-Farben → neu einfärben (Sidebar-Icons sind konstant).
        c = _DARK if self._dark_mode else _LIGHT
        self._mic_btn.setIcon(_qicon("mic", c["textMuted"], c["text"]))
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(_stylesheet(self._dark_mode))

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
        self._pages["topics"] = self._build_topics_page()
        self._pages["map"] = self._build_map_page()
        self._pages["library"] = self._build_library_page()
        self._pages["chat"] = self._build_chat_page()
        for page in self._pages.values():
            self._stack.addWidget(page)
        layout.addWidget(self._stack, 1)
        return widget

    def _build_header(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("headerFrame")
        frame.setFixedHeight(84)
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(28, 0, 28, 0)
        layout.setSpacing(16)

        self._page_title = QLabel(t("header.add"))
        self._page_title.setObjectName("headerPageTitle")
        self._page_subtitle = QLabel(t("header.add_sub"))
        self._page_subtitle.setObjectName("headerPageSubtitle")
        self._page_subtitle.setWordWrap(False)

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
        self._last_page = key
        titles = {
            "add": (t("header.add"), t("header.add_sub")),
            "search": (t("header.search"), t("header.search_sub")),
            "topics": (t("header.topics"), t("header.topics_sub")),
            "map": (t("header.map"), t("header.map_sub")),
            "library": (t("header.library"), t("header.library_sub")),
            "chat": (t("header.chat"), t("header.chat_sub")),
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

        if key == "topics":
            self._on_refresh_topics()
        elif key == "map":
            self._on_refresh_map()
        elif key == "library":
            self._on_refresh_library()
        elif key == "search":
            self._update_search_buckets()

    def _wrap_card(self, elevated: bool = False) -> QFrame:
        card = QFrame()
        card.setObjectName("cardElevated" if elevated else "card")
        return card

    def _build_kessel_spinner(self, parent: QWidget | None = None) -> QFrame:
        """Subtle bubbling indicator that nods to the Kessel metaphor."""
        frame = QFrame(parent)
        frame.setFixedSize(64, 32)
        frame.setObjectName("kesselSpinner")
        bubbles: list[QLabel] = []
        reduced_motion = _prefers_reduced_motion()
        for i in range(3):
            bubble = QLabel(frame)
            bubble.setFixedSize(8, 8)
            bubble.setObjectName("spinnerDot")
            bubble.move(12 + i * 20, 12)
            bubbles.append(bubble)
            if reduced_motion:
                continue
            animation = QPropertyAnimation(bubble, b"pos", frame)
            animation.setDuration(900)
            animation.setStartValue(QPoint(bubble.x(), 16))
            animation.setEndValue(QPoint(bubble.x(), 4))
            animation.setEasingCurve(_SPRING)
            animation.setLoopCount(-1)
            animation.setDirection(
                QPropertyAnimation.Direction.Backward
                if i % 2
                else QPropertyAnimation.Direction.Forward
            )
            animation.start()
        return frame

    def _build_empty_state(
        self,
        title: str,
        subtitle: str,
        cta_text: str | None = None,
        cta_callback: Any | None = None,
    ) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(10)

        # F4-Signature: Der Kessel köchelt auch in Leerzuständen.
        layout.addWidget(self._build_kessel_spinner(), alignment=Qt.AlignmentFlag.AlignCenter)

        title_label = QLabel(title)
        title_label.setObjectName("emptyTitle")
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title_label)

        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("emptySubtitle")
        subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle_label.setWordWrap(False)
        layout.addWidget(subtitle_label)

        if cta_text and cta_callback:
            layout.addSpacing(6)
            cta_btn = QPushButton()
            _cta(cta_btn, cta_text)
            cta_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            cta_btn.clicked.connect(cta_callback)
            layout.addWidget(cta_btn, alignment=Qt.AlignmentFlag.AlignCenter)

        return widget

    def _build_add_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(20)
        c = _DARK if self._dark_mode else _LIGHT

        tabs = QTabWidget()
        tabs.setObjectName("addTabs")

        # --- Tab 1: Text ---
        text_tab = QWidget()
        text_layout = QVBoxLayout(text_tab)
        text_layout.setContentsMargins(20, 20, 20, 20)
        text_layout.setSpacing(12)

        self._add_text = QTextEdit()
        self._add_text.setPlaceholderText(t("add.placeholder"))
        self._add_text.setMinimumHeight(200)
        text_layout.addWidget(self._add_text)

        add_btn = QPushButton()
        _cta(add_btn, t("add.save"))
        add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        add_btn.clicked.connect(self._on_add_text)
        text_layout.addWidget(add_btn, alignment=Qt.AlignmentFlag.AlignRight)
        self._add_btn = add_btn

        tabs.addTab(text_tab, _qicon("text", c["textMuted"], c["accent"]), t("add.tab_text"))
        tabs.setTabToolTip(0, t("add.tab_text_tooltip"))

        # --- Tab 2: URL ---
        url_tab = QWidget()
        url_layout = QVBoxLayout(url_tab)
        url_layout.setContentsMargins(20, 40, 20, 40)
        url_layout.setSpacing(20)

        url_title = QLabel(t("add.tab_url_title"))
        font = url_title.font()
        font.setPointSize(17)
        font.setBold(True)
        url_title.setFont(font)
        theme.set_tracking(url_title, theme.TRACK_SECTION)
        url_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        url_layout.addWidget(url_title)

        url_input_layout = QHBoxLayout()
        url_input_layout.setSpacing(10)
        self._url_input = QLineEdit()
        self._url_input.setPlaceholderText(t("url.placeholder"))
        self._url_input.setMinimumHeight(44)
        self._url_input.returnPressed.connect(self._on_ingest_url)
        url_input_layout.addWidget(self._url_input, 1)

        url_btn = QPushButton()
        _cta(url_btn, t("url.import"))
        url_btn.setMinimumHeight(44)
        url_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        url_btn.clicked.connect(self._on_ingest_url)
        url_input_layout.addWidget(url_btn)
        self._url_btn = url_btn

        url_layout.addLayout(url_input_layout)
        url_layout.addStretch()
        tabs.addTab(url_tab, _qicon("url", c["textMuted"], c["accent"]), t("add.tab_url"))
        tabs.setTabToolTip(1, t("add.tab_url_tooltip"))

        # --- Tab 3: File ---
        file_tab = QWidget()
        file_layout = QVBoxLayout(file_tab)
        file_layout.setContentsMargins(20, 20, 20, 20)

        self._file_drop_zone = QFrame()
        self._file_drop_zone.setObjectName("fileDropZone")
        drop_layout = QVBoxLayout(self._file_drop_zone)
        drop_layout.setContentsMargins(20, 40, 20, 40)
        drop_layout.setSpacing(16)

        file_icon = _icon("upload", 48, c["textSubtle"])
        drop_layout.addWidget(file_icon, alignment=Qt.AlignmentFlag.AlignCenter)

        file_hint = QLabel(t("add.drop_title"))
        font = file_hint.font()
        font.setPointSize(17)
        font.setBold(True)
        file_hint.setFont(font)
        theme.set_tracking(file_hint, theme.TRACK_SECTION)
        file_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(file_hint)

        file_subhint = QLabel(t("file.hint"))
        file_subhint.setObjectName("hintLabel")
        file_subhint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(file_subhint)

        file_btn = QPushButton()
        _cta(file_btn, t("file.choose"))
        file_btn.setObjectName("secondary")
        file_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        file_btn.clicked.connect(self._on_ingest_file)
        drop_layout.addWidget(file_btn, alignment=Qt.AlignmentFlag.AlignCenter)
        self._file_btn = file_btn

        file_layout.addWidget(self._file_drop_zone)
        tabs.addTab(file_tab, _qicon("file", c["textMuted"], c["accent"]), t("add.tab_file"))
        tabs.setTabToolTip(2, t("add.tab_file_tooltip"))

        layout.addWidget(tabs)

        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self._add_spinner = self._build_kessel_spinner(page)
        self._add_spinner.hide()
        status_row.addWidget(self._add_spinner)
        self._add_status = QLabel("")
        self._add_status.setObjectName("statusLabel")
        status_row.addWidget(self._add_status)
        status_row.addStretch()
        layout.addLayout(status_row)

        layout.addStretch()
        return page

    def _build_metric(self, label: str, value: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setObjectName("metricCard")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(4)

        value_label = QLabel(value)
        value_label.setObjectName("metricValue")
        theme.set_tracking(value_label, theme.TRACK_HEADLINE)
        theme.set_tabular_nums(value_label)

        name_label = QLabel(label.upper())
        name_label.setObjectName("metricLabel")
        theme.set_tracking(name_label, theme.TRACK_LABEL)

        layout.addWidget(value_label)
        layout.addWidget(name_label)
        return card, value_label

    def _build_search_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(20)

        search_card = self._wrap_card(elevated=True)
        search_layout = QHBoxLayout(search_card)
        search_layout.setContentsMargins(14, 12, 14, 12)
        search_layout.setSpacing(10)

        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText(t("search.placeholder"))
        self._search_input.returnPressed.connect(self._on_search)
        search_layout.addWidget(self._search_input, 1)

        self._search_bucket = QComboBox()
        self._search_bucket.setPlaceholderText(t("search.filter_topics"))
        self._search_bucket.setFixedWidth(180)
        self._search_bucket.addItem(t("search.filter_topics"), "")
        self._search_bucket.currentIndexChanged.connect(self._on_search)
        search_layout.addWidget(self._search_bucket)

        search_btn = QPushButton()
        _cta(search_btn, t("search.button"))
        search_btn.setCursor(Qt.CursorShape.PointingHandCursor)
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
        self._search_results_layout.setSpacing(10)
        self._search_results_layout.addStretch()
        self._search_scroll.setWidget(self._search_container)
        layout.addWidget(self._search_scroll, 1)

        self._search_empty = self._build_empty_state(
            title=t("search.empty_title"),
            subtitle=t("search.empty_sub"),
        )
        layout.addWidget(self._search_empty, 1)

        self._search_scroll.hide()
        return page

    def _build_topics_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(20)

        header_card = self._wrap_card()
        header = QHBoxLayout(header_card)
        header.setContentsMargins(16, 12, 16, 12)
        header.setSpacing(12)
        self._topic_filter = QLineEdit()
        self._topic_filter.setPlaceholderText(t("topics.placeholder"))
        self._topic_filter.textChanged.connect(self._on_filter_topics)
        header.addWidget(self._topic_filter, 1)
        header.addSpacing(10)

        refine_btn = QPushButton()
        _cta(refine_btn, t("topics.refine"))
        refine_btn.setObjectName("secondary")
        refine_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refine_btn.clicked.connect(self._on_refine_topics)
        header.addWidget(refine_btn)
        self._refine_btn = refine_btn

        refresh_btn = QPushButton()
        _cta(refresh_btn, t("topics.refresh"))
        refresh_btn.setObjectName("secondary")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._on_refresh_topics)
        header.addWidget(refresh_btn)
        layout.addWidget(header_card)

        topics_status_row = QHBoxLayout()
        topics_status_row.setSpacing(8)
        self._topics_spinner = self._build_kessel_spinner(page)
        self._topics_spinner.hide()
        topics_status_row.addWidget(self._topics_spinner)
        self._topics_status = QLabel("")
        self._topics_status.setObjectName("statusLabel")
        topics_status_row.addWidget(self._topics_status)
        topics_status_row.addStretch()
        layout.addLayout(topics_status_row)

        self._topics_scroll = QScrollArea()
        self._topics_scroll.setWidgetResizable(True)
        self._topics_container = QWidget()
        self._topics_layout = QVBoxLayout(self._topics_container)
        self._topics_layout.setContentsMargins(0, 0, 0, 0)
        self._topics_layout.setSpacing(10)
        self._topics_layout.addStretch()
        self._topics_scroll.setWidget(self._topics_container)
        layout.addWidget(self._topics_scroll, 1)

        self._topics_empty = self._build_empty_state(
            title=t("topics.empty_title"),
            subtitle=t("topics.empty_sub"),
            cta_text=t("topics.add_content"),
            cta_callback=lambda: self._select_page("add"),
        )
        layout.addWidget(self._topics_empty, 1)

        self._topics_scroll.hide()
        return page

    def _build_map_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(20)

        header_card = self._wrap_card()
        header = QHBoxLayout(header_card)
        header.setContentsMargins(16, 12, 16, 12)
        header.setSpacing(12)
        refresh_btn = QPushButton()
        _cta(refresh_btn, t("topics.refresh"))
        refresh_btn.setObjectName("secondary")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._on_refresh_map)
        self._map_refresh_btn = refresh_btn
        header.addWidget(refresh_btn)
        header.addStretch()
        layout.addWidget(header_card)

        map_status_row = QHBoxLayout()
        map_status_row.setSpacing(8)
        self._map_spinner = self._build_kessel_spinner(page)
        self._map_spinner.hide()
        map_status_row.addWidget(self._map_spinner)
        self._map_status = QLabel("")
        self._map_status.setObjectName("statusLabel")
        map_status_row.addWidget(self._map_status)
        map_status_row.addStretch()
        layout.addLayout(map_status_row)

        self._map_scroll = QScrollArea()
        self._map_scroll.setWidgetResizable(True)
        self._map_container = QWidget()
        self._map_layout = QHBoxLayout(self._map_container)
        self._map_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._map_layout.setContentsMargins(0, 0, 0, 0)
        self._map_layout.setSpacing(16)
        self._map_scroll.setWidget(self._map_container)
        layout.addWidget(self._map_scroll, 1)

        self._map_empty = self._build_empty_state(
            title=t("topics.empty_title"),
            subtitle=t("topics.empty_sub"),
            cta_text=t("topics.add_content"),
            cta_callback=lambda: self._select_page("add"),
        )
        layout.addWidget(self._map_empty, 1)

        self._map_scroll.hide()
        return page

    def _on_refresh_map(self) -> None:
        self._set_loading("map", True)
        self._run_worker("map")

    def _display_map(self, counts: dict[str, int]) -> None:
        self._set_loading("map", False)
        while self._map_layout.count():
            item = self._map_layout.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

        is_empty = not counts
        self._map_empty.setVisible(is_empty)
        self._map_scroll.setVisible(not is_empty)
        if is_empty:
            return

        max_count = max(counts.values())
        c = _DARK if self._dark_mode else _LIGHT
        for name, count in sorted(counts.items(), key=lambda x: x[1], reverse=True):
            bubble = self._build_map_bubble(name, count, max_count, c)
            self._map_layout.addWidget(bubble)
        self._map_layout.addStretch()

    def _build_map_bubble(self, name: str, count: int, max_count: int, c: dict[str, str]) -> QFrame:
        size = 64 + int(120 * (count / max_count))
        bubble = QFrame()
        bubble.setFixedSize(size, size)
        bubble.setCursor(Qt.CursorShape.PointingHandCursor)
        # Radius 0: quadratische Kacheln statt Kreisen (Designsystem v2).
        bubble.setStyleSheet(
            f"QFrame {{ background-color: {c['tonal']}; "
            f"border: 1px solid {c['hairline']}; }}"
        )
        bubble.setToolTip(t("library.chunks", count=count))
        layout = QVBoxLayout(bubble)
        layout.setContentsMargins(8, 8, 8, 8)
        label = QLabel(name)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet(f"color: {c['text']}; font-weight: 600; font-size: 12px;")
        layout.addWidget(label)
        bubble._kessel_topic = name  # type: ignore[attr-defined]
        bubble.installEventFilter(self)
        return bubble

    def _build_library_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(20)

        header_card = self._wrap_card()
        header = QHBoxLayout(header_card)
        header.setContentsMargins(16, 12, 16, 12)
        header.setSpacing(12)
        refresh_btn = QPushButton()
        _cta(refresh_btn, t("library.refresh"))
        refresh_btn.setObjectName("secondary")
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.clicked.connect(self._on_refresh_library)
        self._library_refresh_btn = refresh_btn
        header.addWidget(refresh_btn)
        header.addStretch()
        layout.addWidget(header_card)

        library_status_row = QHBoxLayout()
        library_status_row.setSpacing(8)
        self._library_spinner = self._build_kessel_spinner(page)
        self._library_spinner.hide()
        library_status_row.addWidget(self._library_spinner)
        self._library_status = QLabel("")
        self._library_status.setObjectName("statusLabel")
        library_status_row.addWidget(self._library_status)
        library_status_row.addStretch()
        layout.addLayout(library_status_row)

        self._library_scroll = QScrollArea()
        self._library_scroll.setWidgetResizable(True)
        self._library_container = QWidget()
        self._library_layout = QVBoxLayout(self._library_container)
        self._library_layout.setContentsMargins(0, 0, 0, 0)
        self._library_layout.setSpacing(10)
        self._library_layout.addStretch()
        self._library_scroll.setWidget(self._library_container)
        layout.addWidget(self._library_scroll, 1)

        self._library_empty = self._build_empty_state(
            title=t("library.empty_title"),
            subtitle=t("library.empty_sub"),
            cta_text=t("topics.add_content"),
            cta_callback=lambda: self._select_page("add"),
        )
        layout.addWidget(self._library_empty, 1)

        self._library_scroll.hide()
        return page

    def _on_refresh_library(self) -> None:
        self._set_loading("library", True)
        self._run_worker("library")

    def _display_library(self, sources: list[tuple[str, int]]) -> None:
        self._set_loading("library", False)
        while self._library_layout.count() > 1:
            item = self._library_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            child_layout = item.layout()
            if child_layout is not None:
                self._clear_layout(child_layout)

        is_empty = not sources
        self._library_empty.setVisible(is_empty)
        self._library_scroll.setVisible(not is_empty)

        for source, count in sources:
            row = self._build_library_row(source, count)
            self._library_layout.insertWidget(self._library_layout.count() - 1, row)

    def _build_library_row(self, source: str, count: int) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 12, 16, 12)
        layout.setSpacing(12)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        name_label = QLabel(source)
        name_label.setObjectName("topicName")
        name_label.setWordWrap(True)
        text_layout.addWidget(name_label)
        count_label = QLabel(t("library.chunks", count=count))
        count_label.setObjectName("topicCount")
        theme.set_tabular_nums(count_label)
        text_layout.addWidget(count_label)
        layout.addLayout(text_layout, 1)

        can_reingest = Path(source).exists() or is_url(source)
        reingest_btn = QPushButton()
        _cta(reingest_btn, t("library.reingest"))
        reingest_btn.setObjectName("secondary")
        reingest_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reingest_btn.setEnabled(can_reingest)
        reingest_btn.clicked.connect(lambda checked=False, s=source: self._on_reingest_source(s))
        layout.addWidget(reingest_btn)

        delete_btn = QPushButton()
        _cta(delete_btn, t("library.delete"))
        delete_btn.setObjectName("dangerButton")
        delete_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        delete_btn.clicked.connect(lambda checked=False, s=source: self._on_delete_source(s))
        layout.addWidget(delete_btn)
        return card

    def _on_reingest_source(self, source: str) -> None:
        reply = QMessageBox.question(
            self,
            t("library.reingest"),
            t("library.reingest_confirm", source=source),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        self._set_loading("library", True)
        self._run_worker("reingest", source=source)

    def _on_delete_source(self, source: str) -> None:
        reply = QMessageBox.question(
            self,
            t("library.delete"),
            t("library.delete_confirm", source=source),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            DocumentStore().delete_source(source)
            self._on_refresh_library()
            self._refresh_stats()
        except Exception as exc:
            QMessageBox.critical(self, t("dialog.error"), str(exc))

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        page_layout = QHBoxLayout(page)
        page_layout.setContentsMargins(28, 24, 28, 24)
        page_layout.setSpacing(0)

        chat_column = QWidget()
        chat_column.setMaximumWidth(720)
        layout = QVBoxLayout(chat_column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        page_layout.addStretch()
        page_layout.addWidget(chat_column, 1)
        page_layout.addStretch()

        history_card = self._wrap_card(elevated=True)
        self._chat_history_card = history_card
        history_layout = QVBoxLayout(history_card)
        history_layout.setContentsMargins(16, 16, 16, 16)

        self._chat_history_scroll = QScrollArea()
        self._chat_history_scroll.setWidgetResizable(True)
        self._chat_history_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        chat_container = QWidget()
        self._chat_history_layout = QVBoxLayout(chat_container)
        self._chat_history_layout.setContentsMargins(0, 0, 0, 0)
        self._chat_history_layout.setSpacing(14)
        self._chat_history_layout.addStretch()
        self._chat_history_scroll.setWidget(chat_container)
        history_layout.addWidget(self._chat_history_scroll)
        layout.addWidget(history_card, 1)

        composer = QFrame()
        composer.setObjectName("composerFrame")
        input_layout = QHBoxLayout(composer)
        input_layout.setContentsMargins(6, 6, 6, 6)
        input_layout.setSpacing(8)
        c = _DARK if self._dark_mode else _LIGHT
        self._chat_input = QTextEdit()
        self._chat_input.setObjectName("chatComposerInput")
        self._chat_input.setPlaceholderText(t("chat.placeholder"))
        self._chat_input.setFixedHeight(52)
        self._chat_input.installEventFilter(self)
        self._chat_input.textChanged.connect(self._sync_chat_composer)
        input_layout.addWidget(self._chat_input, 1)

        mic_btn = QPushButton()
        mic_btn.setObjectName("ghost")
        mic_btn.setIcon(_qicon("mic", c["textMuted"], c["text"]))
        mic_btn.setIconSize(QSize(20, 20))
        mic_btn.setFixedSize(44, 44)
        mic_btn.setToolTip("Spracheingabe (Start/Stop)")
        mic_btn.setAccessibleName("Spracheingabe (Start/Stop)")
        mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        mic_btn.clicked.connect(self._on_mic_clicked)
        input_layout.addWidget(mic_btn)
        self._mic_btn = mic_btn

        send_btn = QPushButton()
        _cta(send_btn, t("chat.send"))
        send_btn.setIcon(_qicon("send", c["onAccent"], c["onAccent"]))
        send_btn.setIconSize(QSize(16, 16))
        send_btn.setMinimumHeight(44)
        send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        send_btn.clicked.connect(self._on_chat)
        input_layout.addWidget(send_btn)
        self._send_btn = send_btn

        layout.addWidget(composer)

        clear_btn = QPushButton(t("chat.clear"))
        clear_btn.setObjectName("ghost")
        clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        clear_btn.clicked.connect(self._on_clear_chat)
        layout.addWidget(clear_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        self._chat_clear_btn = clear_btn

        self._chat_empty = self._build_empty_state(
            title=t("chat.empty_title"),
            subtitle=t("chat.empty_sub"),
        )
        self._chat_empty.setVisible(False)
        history_layout.addWidget(self._chat_empty)

        self._sync_chat_composer()

        return page

    def _sync_chat_composer(self) -> None:
        """Resize the multiline composer and enable Send only for valid input."""
        document_height = int(self._chat_input.document().size().height())
        self._chat_input.setFixedHeight(max(52, min(96, document_height + 20)))
        self._send_btn.setEnabled(
            bool(self._chat_input.toPlainText().strip()) and not self._chat_busy
        )

    def _set_chat_has_messages(self, has_messages: bool) -> None:
        """Keep history, empty state and destructive actions mutually consistent."""
        self._chat_empty.setVisible(not has_messages)
        self._chat_history_scroll.setVisible(has_messages)
        self._chat_clear_btn.setVisible(has_messages)
        self._chat_history_card.setObjectName("cardElevated" if has_messages else "chatHistoryEmpty")
        style = self._chat_history_card.style()
        style.unpolish(self._chat_history_card)
        style.polish(self._chat_history_card)

    def eventFilter(self, source: Any, event: Any) -> bool:
        if source is self._chat_input and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            modifiers = event.modifiers()
            if key == Qt.Key.Key_Return and not (modifiers & Qt.KeyboardModifier.ShiftModifier):
                self._on_chat()
                return True
        if event.type() == QEvent.Type.KeyPress and event.key() in {
            Qt.Key.Key_Return,
            Qt.Key.Key_Enter,
            Qt.Key.Key_Space,
        }:
            result = getattr(source, "_kessel_result", None)
            if result is not None:
                self._on_search_result_clicked(result)
                return True
            topic = getattr(source, "_kessel_topic", None)
            if topic is not None:
                self._on_topic_clicked(topic)
                return True
        if event.type() == QEvent.Type.MouseButtonPress:
            result = getattr(source, "_kessel_result", None)
            if result is not None:
                self._on_search_result_clicked(result)
                return True
            topic = getattr(source, "_kessel_topic", None)
            if topic is not None:
                self._on_topic_clicked(topic)
                return True
        return super().eventFilter(source, event)

    def _load_chat_history(self) -> None:
        self._clear_chat_history()
        messages = get_messages()
        for msg in messages:
            self._append_chat_message(msg["role"], msg["content"])
        has_msgs = len(messages) > 0
        self._set_chat_has_messages(has_msgs)

    def _clear_chat_history(self) -> None:
        self._remove_typing_indicator()
        while self._chat_history_layout.count() > 1:
            item = self._chat_history_layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            child_layout = item.layout()
            if child_layout is not None:
                self._clear_layout(child_layout)

    def _clear_layout(self, layout: QLayout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item is None:
                continue
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            child_layout = item.layout()
            if child_layout is not None:
                self._clear_layout(child_layout)

    def _create_bubble_widget(self, role: str, content: str) -> QFrame:
        """Build a real chat bubble widget with selectable text and source chips."""
        bubble = QFrame()
        bubble.setObjectName("chatBubbleUser" if role == "user" else "chatBubbleAssistant")
        bubble.setMaximumWidth(700)

        layout = QVBoxLayout(bubble)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        visible_content = strip_markers(content) if role != "user" else content
        text_label = QLabel(self._markdown_to_html(visible_content))
        text_label.setWordWrap(True)
        text_label.setTextFormat(Qt.TextFormat.RichText)
        text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text_label.setObjectName("chatBubbleText")
        layout.addWidget(text_label)

        longest_line = max(
            (line for line in visible_content.splitlines() if line.strip()),
            default=visible_content,
        )
        readable_width = text_label.fontMetrics().horizontalAdvance(longest_line) + 32
        bubble.setMinimumWidth(max(160, min(520, readable_width)))

        if role != "user":
            evidence = parse_evidence(content)
            old_sources = legacy_sources(content) if not evidence else []
            if evidence or old_sources:
                chip_layout = QHBoxLayout()
                chip_layout.setSpacing(6)
                for ref in evidence[:5]:
                    chip = self._evidence_button(ref)
                    chip_layout.addWidget(chip)
                for source in old_sources[:5]:
                    legacy_chip = QLabel(display_source_name(source))
                    legacy_chip.setObjectName("sourceChip")
                    chip_layout.addWidget(legacy_chip)
                chip_layout.addStretch()
                layout.addLayout(chip_layout)

            if is_general_knowledge(content):
                badge = QLabel(t("chat.general_knowledge_badge"))
                badge.setObjectName("knowledgeBadge")
                layout.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)

            if is_inventory_response(content):
                badge = QLabel(t("chat.inventory_badge"))
                badge.setObjectName("knowledgeBadge")
                layout.addWidget(badge, alignment=Qt.AlignmentFlag.AlignLeft)

            unanswered_question = parse_no_evidence_question(content)
            if unanswered_question:
                general_btn = QPushButton(t("chat.use_general_knowledge"))
                general_btn.setObjectName("secondary")
                general_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                general_btn.clicked.connect(
                    lambda checked=False, question=unanswered_question: (
                        self._on_general_knowledge(question)
                    )
                )
                layout.addWidget(general_btn, alignment=Qt.AlignmentFlag.AlignLeft)

        return bubble

    def _append_chat_message(self, role: str, content: str) -> None:
        self._chat_empty.setVisible(False)
        bubble = self._create_bubble_widget(role, content)
        row = QHBoxLayout()
        row.setSpacing(0)
        if role == "user":
            row.addStretch()
            row.addWidget(bubble)
        else:
            row.addWidget(bubble)
            row.addStretch()
        index = self._chat_history_layout.count() - 1
        self._chat_history_layout.insertLayout(index, row)
        QTimer.singleShot(0, self._scroll_chat_to_bottom)

    def _scroll_chat_to_bottom(self) -> None:
        scrollbar = self._chat_history_scroll.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _evidence_button(self, ref: EvidenceRef) -> QPushButton:
        source_name = display_source_name(ref.source)
        button = QPushButton(
            f"{source_name} · {t('chat.evidence_section', section=ref.index + 1)}"
        )
        button.setObjectName("sourceChip")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(t("chat.evidence"))
        button.clicked.connect(lambda checked=False, evidence=ref: self._show_evidence(evidence))
        return button

    def _show_evidence(self, ref: EvidenceRef) -> None:
        """Show the exact stored text chunk behind a verified citation."""
        chunk = next(
            (
                item
                for item in DocumentStore().get_source_chunks(ref.source)
                if item.id == ref.chunk_id or item.index == ref.index
            ),
            None,
        )
        source_name = display_source_name(ref.source)
        dialog = QDialog(self)
        dialog.setWindowTitle(t("chat.evidence_title", source=source_name))
        dialog.setMinimumSize(620, 420)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)

        title = QLabel(source_name)
        title.setObjectName("emptyTitle")
        layout.addWidget(title)
        section = QLabel(t("chat.evidence_section", section=ref.index + 1))
        section.setObjectName("statusLabel")
        layout.addWidget(section)

        excerpt = QTextEdit()
        excerpt.setReadOnly(True)
        excerpt.setPlainText(chunk.content if chunk is not None else t("chat.evidence_missing"))
        layout.addWidget(excerpt, 1)

        close_btn = QPushButton(t("toast.close"))
        close_btn.setObjectName("secondary")
        close_btn.clicked.connect(dialog.accept)
        layout.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    def _markdown_to_html(self, text: str) -> str:
        # Escape raw HTML first so only Markdown syntax is converted.
        # This prevents injected HTML/JS and remote resources from being rendered.
        safe_text = html.escape(text)
        md = markdown.Markdown(extensions=["nl2br"])
        converted = md.convert(safe_text)
        # Strip any images to avoid QTextEdit loading remote tracking pixels.
        converted = re.sub(r"<img[^>]*>", "", converted, flags=re.IGNORECASE)
        return converted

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
                self._show_toast(
                    t("toast.importing", name=path.name), kind="info", duration_ms=1500
                )
                self._run_worker("ingest", path=path)
        event.acceptProposedAction()

    def _open_settings(self) -> None:
        lang_before = current_language()
        dialog = SettingsDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self._show_toast(t("toast.settings_saved"), kind="success")
            if current_language() != lang_before:
                self._retranslate_ui()
                self._show_toast(t("settings.restart_required"), kind="info", duration_ms=4000)
            if dialog.data_was_cleared():
                self._refresh_stats()
                self._load_chat_history()

    def _show_health_dialog(self, missing: list[str], error: str | None) -> None:
        """Warn the user when Ollama is missing or required models are absent."""
        dialog = QDialog(self)
        dialog.setWindowTitle(t("health.title"))
        dialog.setMinimumWidth(420)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(20)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 20, 20, 20)
        card_layout.setSpacing(12)

        title = QLabel(t("health.title"))
        title.setObjectName("emptyTitle")
        card_layout.addWidget(title)

        if error:
            msg = QLabel(t("health.connection_error", error=error))
        else:
            msg = QLabel(t("health.missing_models", models=", ".join(missing)))
        msg.setWordWrap(True)
        card_layout.addWidget(msg)

        hint = QLabel(t("health.hint"))
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        card_layout.addWidget(hint)

        layout.addWidget(card)

        buttons = QHBoxLayout()
        buttons.addStretch()
        ok_btn = QPushButton()
        _cta(ok_btn, t("health.continue_anyway"))
        ok_btn.setObjectName("secondary")
        ok_btn.clicked.connect(dialog.accept)
        buttons.addWidget(ok_btn)

        if missing and not error:
            pull_btn = QPushButton()
            _cta(pull_btn, t("health.pull_models"))
            pull_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            pull_btn.clicked.connect(lambda: self._pull_models(missing, dialog))
            buttons.addWidget(pull_btn)

        layout.addLayout(buttons)
        dialog.exec()

    def _pull_models(self, models: list[str], parent: QDialog) -> None:
        """Start pulling missing models in the background."""
        parent.accept()
        self._run_worker("pull_models", models=models)

    def _run_worker(self, task: str, **kwargs: Any) -> Worker:
        worker = Worker(task, **kwargs)
        self._active_workers.append(worker)
        worker.finished.connect(lambda result, w=worker: self._cleanup_worker(w, result))
        worker.error.connect(lambda msg, w=worker: self._cleanup_worker_error(w, msg))
        worker.progress.connect(lambda token, w=worker: self._on_worker_progress(w.task, token))
        worker.start()
        return worker

    def _on_worker_progress(self, task: str, token: str) -> None:
        if task == "chat":
            if self._streaming_label is None:
                self._streaming_label = self._start_streaming_answer()
            self._streaming_text += token
            self._streaming_label.setText(self._markdown_to_html(self._streaming_text))
            QTimer.singleShot(0, self._scroll_chat_to_bottom)
        elif task == "ingest":
            self._add_status.setText(token)

    def _start_streaming_answer(self) -> QLabel:
        """Insert an empty assistant bubble and return its text label."""
        self._chat_empty.setVisible(False)
        self._remove_typing_indicator()
        bubble = self._create_bubble_widget("assistant", "")
        row = QHBoxLayout()
        row.setSpacing(0)
        row.addWidget(bubble)
        row.addStretch()
        index = self._chat_history_layout.count() - 1
        self._chat_history_layout.insertLayout(index, row)
        self._streaming_bubble = bubble
        label = bubble.findChild(QLabel, "chatBubbleText")
        if label is None:
            label = QLabel()
        QTimer.singleShot(0, self._scroll_chat_to_bottom)
        return label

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
            self._add_btn.setText((t("add.save") + "…").upper() if loading else t("add.save").upper())
        elif task == "ingest" or task == "ingest_url":
            self._file_btn.setEnabled(not loading)
            self._url_btn.setEnabled(not loading)
            self._add_spinner.setVisible(loading)
        elif task == "search":
            self._search_btn.setEnabled(not loading)
            self._search_btn.setText(
                t("search.running").upper() if loading else t("search.button").upper()
            )
        elif task in {"chat", "chat_general"}:
            self._chat_busy = loading
            self._send_btn.setText(
                t("chat.thinking").upper() if loading else t("chat.send").upper()
            )
            self._sync_chat_composer()
        elif task == "refine_buckets":
            self._refine_btn.setEnabled(not loading)
            self._refine_btn.setText(
                t("topics.refining").upper() if loading else t("topics.refine").upper()
            )
        elif task == "buckets":
            self._topics_spinner.setVisible(loading)
            self._topics_status.setText(t("topics.loading") if loading else "")
        elif task == "map":
            self._map_spinner.setVisible(loading)
            self._map_status.setText(t("map.loading") if loading else "")
            if hasattr(self, "_map_refresh_btn"):
                self._map_refresh_btn.setEnabled(not loading)
        elif task == "library":
            self._library_refresh_btn.setEnabled(not loading)
            self._library_spinner.setVisible(loading)
            self._library_status.setText(t("library.loading") if loading else "")

    def _handle_result(self, task: str, result: Any) -> None:
        if task == "add" or task == "ingest" or task == "ingest_url":
            if task == "ingest":
                count, skipped, errors = result
                summary = t(
                    "toast.ingest_summary", count=count, skipped=skipped, errors=len(errors)
                )
                self._add_status.setText(summary)
                self._show_toast(summary, kind="success")
            else:
                self._add_status.setText(t("toast.saved", count=result))
                self._show_toast(t("toast.saved", count=result), kind="success")
            self._refresh_stats()
        elif task == "search":
            self._search_result_data = result
            self._display_search_results(result)
        elif task == "buckets":
            self._topics_data = result
            self._display_topics(result)
        elif task == "map":
            self._display_map(result)
        elif task == "refine_buckets":
            self._topics_data = list_buckets()
            self._display_topics(self._topics_data)
            self._show_toast(t("toast.refined", count=len(result)), kind="success")
        elif task in {"chat", "chat_general"}:
            self._remove_typing_indicator()
            if self._streaming_bubble is None:
                self._append_chat_message("assistant", result)
            else:
                if self._streaming_label is not None:
                    self._streaming_label.setText(self._markdown_to_html(strip_markers(result)))
                evidence = parse_evidence(result)
                old_sources = legacy_sources(result) if not evidence else []
                if evidence or old_sources:
                    chip_layout = QHBoxLayout()
                    chip_layout.setSpacing(6)
                    for ref in evidence[:5]:
                        chip = self._evidence_button(ref)
                        chip_layout.addWidget(chip)
                    for source in old_sources[:5]:
                        legacy_chip = QLabel(display_source_name(source))
                        legacy_chip.setObjectName("sourceChip")
                        chip_layout.addWidget(legacy_chip)
                    chip_layout.addStretch()
                    cast(QVBoxLayout, self._streaming_bubble.layout()).addLayout(chip_layout)
                if is_inventory_response(result):
                    badge = QLabel(t("chat.inventory_badge"))
                    badge.setObjectName("knowledgeBadge")
                    cast(QVBoxLayout, self._streaming_bubble.layout()).addWidget(badge)
                unanswered_question = parse_no_evidence_question(result)
                if unanswered_question:
                    general_btn = QPushButton(t("chat.use_general_knowledge"))
                    general_btn.setObjectName("secondary")
                    general_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    general_btn.clicked.connect(
                        lambda checked=False, question=unanswered_question: (
                            self._on_general_knowledge(question)
                        )
                    )
                    cast(QVBoxLayout, self._streaming_bubble.layout()).addWidget(general_btn)
                self._streaming_bubble = None
                self._streaming_label = None
                self._streaming_text = ""
            self._chat_empty.setVisible(False)
        elif task == "health_check":
            healthy, missing, error = result
            if not healthy:
                self._show_health_dialog(missing, error)
        elif task == "pull_models":
            self._show_toast(t("health.models_ready", models=", ".join(result)), kind="success")
        elif task == "stats":
            self._update_stats(result)
        elif task == "library":
            self._display_library(result)
        elif task == "reingest":
            self._show_toast(t("toast.saved", count=result), kind="success")
            self._on_refresh_library()
            self._refresh_stats()

    def _handle_error(self, task: str) -> None:
        if task in {"chat", "chat_general"}:
            self._remove_typing_indicator()
            self._streaming_bubble = None
            self._streaming_label = None
            self._streaming_text = ""
            self._append_chat_message("assistant", t("chat.error_response"))

    def _show_typing_indicator(self) -> None:
        if self._typing_indicator_row is not None:
            return
        self._chat_empty.setVisible(False)
        bubble = QFrame()
        bubble.setObjectName("chatBubbleAssistant")
        bubble.setMaximumWidth(700)
        layout = QVBoxLayout(bubble)
        layout.setContentsMargins(12, 12, 12, 12)
        label = QLabel(t("chat.thinking"))
        label.setObjectName("typingIndicator")
        layout.addWidget(label)

        row = QHBoxLayout()
        row.setSpacing(0)
        row.addWidget(bubble)
        row.addStretch()
        index = self._chat_history_layout.count() - 1
        self._chat_history_layout.insertLayout(index, row)
        self._typing_indicator_row = row
        QTimer.singleShot(0, self._scroll_chat_to_bottom)

    def _remove_typing_indicator(self) -> None:
        if self._typing_indicator_row is None:
            return
        self._clear_layout(self._typing_indicator_row)
        self._chat_history_layout.removeItem(self._typing_indicator_row)
        self._typing_indicator_row = None
        self._scroll_chat_to_bottom()

    def _refresh_stats(self) -> None:
        self._run_worker("stats")

    def _update_stats(self, stats: dict[str, int]) -> None:
        entries = stats.get("chunks", 0)
        topics = stats.get("buckets", 0)
        if hasattr(self, "_stat_entries_value"):
            self._stat_entries_value.setText(str(entries))
        if hasattr(self, "_stat_topics_value"):
            self._stat_topics_value.setText(str(topics))
        if hasattr(self, "_add_welcome"):
            self._add_welcome.setVisible(entries == 0)

    def _on_add_text(self) -> None:
        text = self._add_text.toPlainText().strip()
        if not text:
            return
        self._set_loading("add", True)
        self._add_status.setText(t("add.save") + "…")
        self._run_worker("add", text=text)
        self._add_text.clear()

    def _on_ingest_url(self) -> None:
        url = self._url_input.text().strip()
        if not url or not is_url(url):
            self._show_toast(t("toast.invalid_url"), kind="error")
            return
        self._set_loading("ingest_url", True)
        self._add_status.setText(t("url.import") + "…")
        self._run_worker("ingest_url", url=url)
        self._url_input.clear()

    def _on_ingest_file(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            t("file.choose"),
            "",
            t("file.dialog_filter"),
        )
        if not path_str:
            path_str = QFileDialog.getExistingDirectory(self, t("file.choose"))
        if not path_str:
            return
        self._set_loading("ingest", True)
        self._add_status.setText(t("file.choose") + "…")
        self._run_worker("ingest", path=Path(path_str))

    def _update_search_buckets(self) -> None:
        current = self._search_bucket.currentData()
        self._search_bucket.clear()
        self._search_bucket.addItem(t("search.filter_topics"), "")
        buckets = sorted(list_buckets(DocumentStore()))
        for bucket in buckets:
            self._search_bucket.addItem(bucket, bucket)
        if current:
            index = self._search_bucket.findData(current)
            if index >= 0:
                self._search_bucket.setCurrentIndex(index)

    def _on_search(self) -> None:
        query = self._search_input.text().strip()
        if not query:
            return
        self._set_loading("search", True)
        bucket = self._search_bucket.currentData()
        if not bucket:
            bucket = None
        self._clear_search_results()
        self._search_empty.setVisible(False)
        self._search_scroll.show()
        self._search_count.setText(t("search.running"))
        self._run_worker("search", query=query, bucket=bucket)

    def _clear_search_results(self) -> None:
        while self._search_results_layout.count() > 1:
            item = self._search_results_layout.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

    def _on_refresh_topics(self) -> None:
        self._set_loading("buckets", True)
        self._run_worker("buckets")

    def _on_refine_topics(self) -> None:
        self._set_loading("refine_buckets", True)
        self._run_worker("refine_buckets")

    def _on_filter_topics(self, text: str) -> None:
        text = text.strip().lower()
        if not text:
            self._display_topics(self._topics_data)
            return
        filtered = {
            name: count for name, count in self._topics_data.items() if text in name.lower()
        }
        self._display_topics(filtered)

    def _on_mic_clicked(self) -> None:
        try:
            from kessel.audio import AudioRecorder

            c = _DARK if self._dark_mode else _LIGHT
            if not hasattr(self, "_audio_recorder"):
                self._audio_recorder = AudioRecorder()

            if not getattr(self._audio_recorder, "_is_recording", False):
                self._audio_recorder.start()
                self._mic_btn.setIcon(_qicon("stop", c["textMuted"], c["text"]))
                self._chat_input.setPlaceholderText(t("chat.recording"))
            else:
                self._mic_btn.setIcon(QIcon())
                self._mic_btn.setText("…")
                self._chat_input.setPlaceholderText(t("chat.transcribing"))
                audio_data = self._audio_recorder.stop()

                self._audio_transcriber = AudioTranscriber(audio_data)
                self._audio_transcriber.finished_transcription.connect(
                    self._on_transcription_finished
                )
                self._audio_transcriber.error.connect(self._on_transcription_error)
                self._audio_transcriber.start()
        except Exception as exc:
            QMessageBox.critical(self, t("chat.microphone_error"), str(exc))
            self._mic_btn.setText("")
            c = _DARK if self._dark_mode else _LIGHT
            self._mic_btn.setIcon(_qicon("mic", c["textMuted"], c["text"]))
            self._chat_input.setPlaceholderText(t("chat.placeholder"))

    def _on_transcription_finished(self, text: str) -> None:
        self._mic_btn.setText("")
        c = _DARK if self._dark_mode else _LIGHT
        self._mic_btn.setIcon(_qicon("mic", c["textMuted"], c["text"]))
        self._chat_input.setPlaceholderText(t("chat.placeholder"))
        if text:
            current = self._chat_input.toPlainText()
            self._chat_input.setText((current + " " + text).strip())

    def _on_transcription_error(self, error: str) -> None:
        c = _DARK if self._dark_mode else _LIGHT
        self._mic_btn.setIcon(_qicon("mic", c["textMuted"], c["text"]))
        self._chat_input.setPlaceholderText(t("chat.placeholder"))
        QMessageBox.warning(self, t("chat.transcription_error"), error)

    def _on_chat(self) -> None:
        question = self._chat_input.toPlainText().strip()
        if not question:
            return
        self._append_chat_message("user", question)
        self._chat_input.clear()
        self._set_chat_has_messages(True)
        self._set_loading("chat", True)
        self._show_typing_indicator()
        self._run_worker("chat", question=question)

    def _on_general_knowledge(self, question: str) -> None:
        """Run the non-Kessel fallback only after an explicit button click."""
        if self._chat_busy:
            return
        self._set_loading("chat_general", True)
        self._show_typing_indicator()
        self._run_worker("chat_general", question=question)

    def _on_clear_chat(self) -> None:
        reply = QMessageBox.question(
            self,
            t("chat.clear"),
            t("chat.clear_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        clear_history()
        self._clear_chat_history()
        self._set_chat_has_messages(False)
        self._show_toast(t("toast.history_cleared"), kind="info")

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
        self._search_count.setText(t("search.results_count", count=len(results)))

        for result in results:
            card = self._build_search_result_card(result)
            self._search_results_layout.insertWidget(self._search_results_layout.count() - 1, card)

    def _build_search_result_card(self, result: Any) -> QFrame:
        card = QFrame()
        card.setObjectName("resultCard")
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        score = result.score
        source = result.chunk.source or t("sources.unknown")
        bucket = result.chunk.bucket or "-"
        content = result.chunk.content.replace("\n", " ")

        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(self._build_badge(source, secondary=True))
        if bucket != "-":
            top.addWidget(self._build_badge(bucket, secondary=True))
        top.addStretch()
        layout.addLayout(top)

        preview = QLabel(content[:220])
        preview.setObjectName("resultPreview")
        preview.setWordWrap(True)
        layout.addWidget(preview)

        layout.addWidget(self._build_relevance_bar(score))

        if len(content) > 220:
            expand_btn = QPushButton(t("expand.more"))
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
                    btn.setText(t("expand.less"))
                else:
                    lbl.setText(full[:220])
                    btn.setText(t("expand.more"))

            expand_btn.toggled.connect(toggle)
            layout.addWidget(expand_btn)

        card._kessel_result = result  # type: ignore[attr-defined]
        card.setAccessibleName(f"{source}: {content[:120]}")
        card.installEventFilter(self)
        return card

    def _on_search_result_clicked(self, result: Any) -> None:
        """Open the source file, URL or show the full chunk text."""
        source = result.chunk.source or ""
        path = Path(source)
        if path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.resolve())))
            return
        parsed = urlparse(source)
        if parsed.scheme in {"http", "https"}:
            QDesktopServices.openUrl(QUrl(source))
            return
        QMessageBox.information(self, t("sources.source"), result.chunk.content)

    def _build_relevance_bar(self, score: float) -> QFrame:
        """Visual relevance indicator: a small horizontal bar plus percentage."""
        c = _DARK if self._dark_mode else _LIGHT
        percent = max(0, min(100, int(round(score * 100))))
        container = QFrame()
        container.setFixedHeight(18)
        container_layout = QHBoxLayout(container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        container_layout.setSpacing(6)

        track = QFrame()
        track.setFixedHeight(4)
        track.setStyleSheet(f"QFrame {{ background-color: {c['tonal']}; }}")
        track_layout = QHBoxLayout(track)
        track_layout.setContentsMargins(0, 0, 0, 0)
        track_layout.setSpacing(0)

        fill = QFrame()
        fill.setStyleSheet(f"QFrame {{ background-color: {c['accent']}; }}")
        empty = QFrame()
        empty.setStyleSheet("QFrame { background-color: transparent; }")
        track_layout.addWidget(fill, percent)
        track_layout.addWidget(empty, 100 - percent)

        label = QLabel(f"{percent}%")
        label.setStyleSheet(f"color: {c['textSubtle']}; font-size: 12px; font-weight: 600;")
        theme.set_tabular_nums(label)
        label.setFixedWidth(36)
        label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        container_layout.addWidget(track, 1)
        container_layout.addWidget(label)
        return container

    def _build_badge(self, text: str, secondary: bool = False, accent: bool = False) -> QFrame:
        badge = QFrame()
        badge.setObjectName(
            "badgeAccent" if accent else ("badgeSecondary" if secondary else "badge")
        )
        layout = QHBoxLayout(badge)
        layout.setContentsMargins(6, 3, 6, 3)
        label = QLabel(text)
        label.setStyleSheet(
            "background-color: transparent; color: inherit; font-size: 10px; font-weight: 700;"
        )
        theme.set_tracking(label, theme.TRACK_LABEL)
        layout.addWidget(label)
        return badge

    def _display_topics(self, topics: dict[str, int]) -> None:
        self._set_loading("buckets", False)
        while self._topics_layout.count() > 1:
            item = self._topics_layout.takeAt(0)
            if item is not None:
                widget = item.widget()
                if widget is not None:
                    widget.deleteLater()

        if not topics:
            self._topics_scroll.hide()
            self._topics_empty.setVisible(True)
            return

        self._topics_empty.setVisible(False)
        self._topics_scroll.show()

        for name, count in sorted(topics.items(), key=lambda x: x[1], reverse=True):
            card = self._build_topic_card(name, count)
            self._topics_layout.insertWidget(self._topics_layout.count() - 1, card)

    def _build_topic_card(self, name: str, count: int) -> QFrame:
        card = QFrame()
        card.setObjectName("topicCard")
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        card.setAccessibleName(
            f"{name}, "
            + (
                t("topics.entry_count", count=count)
                if count == 1
                else t("topics.entries_count", count=count)
            )
        )
        layout = QHBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)
        name_label = QLabel(name)
        name_label.setObjectName("topicName")
        text_layout.addWidget(name_label)
        count_label = QLabel(
            t("topics.entry_count", count=count)
            if count == 1
            else t("topics.entries_count", count=count)
        )
        count_label.setObjectName("topicCount")
        text_layout.addWidget(count_label)
        layout.addLayout(text_layout, 1)

        card._kessel_topic = name  # type: ignore[attr-defined]
        card.installEventFilter(self)
        return card

    def _on_topic_clicked(self, name: str) -> None:
        """Filter search to the selected topic bucket."""
        self._search_bucket.setCurrentIndex(self._search_bucket.findData(name))
        self._select_page("search")
        self._on_search()


def run_desktop() -> None:
    """Start the desktop application."""
    load_config()

    app = QApplication(sys.argv)
    instance_socket = QLocalSocket()
    instance_socket.connectToServer("com.kessel.app")
    if instance_socket.waitForConnected(250):
        instance_socket.write(b"activate")
        instance_socket.waitForBytesWritten(250)
        return

    QLocalServer.removeServer("com.kessel.app")
    instance_server = QLocalServer()
    instance_server.listen("com.kessel.app")
    theme.register_fonts()
    app.setFont(theme.app_font())
    app.setWindowIcon(QIcon(str(_APP_ICON_PATH)))

    startup_settings = QSettings("kessel", "Kessel")
    saved_theme_mode = str(startup_settings.value("theme_mode", "system"))
    theme_mode = saved_theme_mode if saved_theme_mode in _THEME_MODES else "system"
    dark_mode = _dark_for_theme_mode(theme_mode)
    app.setStyleSheet(theme.stylesheet(dark=dark_mode))

    window = KesselWindow()

    def activate_existing_window() -> None:
        connection = instance_server.nextPendingConnection()
        if connection is not None:
            connection.waitForReadyRead(100)
            connection.deleteLater()
        window.show()
        window.raise_()
        window.activateWindow()

    instance_server.newConnection.connect(activate_existing_window)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    run_desktop()
