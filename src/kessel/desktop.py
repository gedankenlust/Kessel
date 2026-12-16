"""Main window of the Kessel desktop app."""

from __future__ import annotations

import html
import os
import re
import sys
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Any

import markdown
from PySide6.QtCore import (
    QByteArray,
    QEasingCurve,
    QEvent,
    QObject,
    QPoint,
    QPropertyAnimation,
    QSettings,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
    QUrl,
)
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from kessel import theme
from kessel.chat_history import clear_history, get_messages
from kessel.config import get_settings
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
from kessel.i18n import current_language, t, tn
from kessel.ingest import is_url
from kessel.llm import list_models
from kessel.models import DocumentChunk, SearchResult
from kessel.omnibox import OmniboxDialog
from kessel.settings_dialog import SettingsDialog
from kessel.store import DocumentStore
from kessel.topic_map import TopicMap
from kessel.widgets import (
    Toast,
    app_icon_path,
    button_icon,
    prefers_reduced_motion,
    set_button_text,
    svg_icon,
)
from kessel.worker import AudioTranscriber, ImportSummary, Worker

_INSTANCE_NAME = "com.kessel.app"
_THEME_MODES = ("system", "light", "dark")
_PAGES = ("add", "search", "topics", "map", "library", "chat")
_PAGE_ICONS = {"library": "document"}
_PREVIEW_CHARS = 220
_MAX_EVIDENCE_CHIPS = 6
_EXIT_GRACE_MS = 5000


def _system_prefers_dark() -> bool:
    """Return the current system color-scheme preference."""
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return False
    return app.styleHints().colorScheme() == Qt.ColorScheme.Dark


def _is_dark(mode: str) -> bool:
    """Resolve a theme mode to an effective dark-mode boolean."""
    return _system_prefers_dark() if mode == "system" else mode == "dark"


def _saved_theme_mode(settings: QSettings) -> str:
    mode = str(settings.value("theme_mode", "system"))
    return mode if mode in _THEME_MODES else "system"


def _clear_layout(layout: QLayout, keep: int = 0) -> None:
    """Delete everything in a layout except its last ``keep`` items."""
    while layout.count() > keep:
        item = layout.takeAt(0)
        if item is None:
            break
        widget, child = item.widget(), item.layout()
        if widget is not None:
            widget.hide()
            widget.deleteLater()
        elif child is not None:
            _clear_layout(child)


def _label(text: str, name: str, wrap: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName(name)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(wrap)
    return label


def _button(
    text: str, on_click: Callable[[], object], name: str = "", icon: QIcon | None = None
) -> QPushButton:
    button = QPushButton()
    set_button_text(button, text)
    if name:
        button.setObjectName(name)
    if icon is not None:
        button.setIcon(icon)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.clicked.connect(lambda: on_click())
    return button


def _source_location(source: str) -> str:
    """Describe where a source lives, or nothing for notes typed into Kessel."""
    if is_url(source):
        return source
    path = Path(source)
    if not path.is_absolute():
        return ""
    home = Path.home()
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else source


def markdown_to_html(text: str) -> str:
    """Render Markdown while keeping raw HTML and remote images out."""
    converted = markdown.Markdown(extensions=["nl2br", "sane_lists"]).convert(html.escape(text))
    converted = re.sub(r"<img[^>]*>", "", converted, flags=re.IGNORECASE)
    return re.sub(r"\[K(\d+)\]", r"<b>[\1]</b>", converted)


class KesselWindow(QMainWindow):
    """Main window of the Kessel desktop app."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(t("app.title"))
        self.setMinimumSize(960, 640)
        self.setAcceptDrops(True)

        self._settings = QSettings("kessel", "Kessel")
        self._workers: list[Worker] = []
        self._imports: list[Worker] = []
        self._cancelled: ImportSummary | None = None
        self._theme_mode = _saved_theme_mode(self._settings)
        self._dark = _is_dark(self._theme_mode)
        self._chat_busy = False
        self._topics: dict[str, int] = {}
        self._library: list[tuple[str, int]] = []
        self._typing_row: QHBoxLayout | None = None
        self._toast: Toast | None = None
        self._recorder: Any = None
        self._transcriber: AudioTranscriber | None = None

        geometry = self._settings.value("geometry")
        if not (isinstance(geometry, QByteArray) and self.restoreGeometry(geometry)):
            self.resize(1240, 800)

        self._build_ui()
        self._setup_shortcuts()
        saved_page = str(self._settings.value("last_page", "add"))
        self._select_page(saved_page if saved_page in _PAGES else "add")

        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.styleHints().colorSchemeChanged.connect(self._on_system_theme_changed)
        QTimer.singleShot(300, self._check_health)

    @property
    def _colors(self) -> dict[str, str]:
        return theme.DARK if self._dark else theme.LIGHT

    # -- window -----------------------------------------------------------------------------

    def _build_ui(self) -> None:
        """Create all widgets; called again after a language change."""
        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_sidebar())
        layout.addWidget(self._build_main(), 1)

        self._drop_overlay = QFrame(central)
        self._drop_overlay.setObjectName("dropOverlay")
        overlay_layout = QVBoxLayout(self._drop_overlay)
        overlay_label = QLabel(t("drop.here"))
        overlay_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        overlay_layout.addWidget(overlay_label)
        self._drop_overlay.hide()

        self.setCentralWidget(central)
        self._typing_row = None
        self._load_chat_history()
        self._show_import_state()

    def _setup_shortcuts(self) -> None:
        shortcuts: list[tuple[str, Callable[[], object]]] = [
            (f"Ctrl+{number}", partial(self._select_page, page))
            for number, page in enumerate(_PAGES, start=1)
        ]
        shortcuts += [
            ("Ctrl+O", self._choose_files),
            ("Ctrl+Shift+O", self._choose_folder),
            ("Ctrl+K", self._open_omnibox),
            ("Ctrl+,", self._open_settings),
        ]
        for sequence, handler in shortcuts:
            QShortcut(QKeySequence(sequence), self).activated.connect(handler)

    def closeEvent(self, event: Any) -> None:
        """Remember the window state."""
        self._settings.setValue("geometry", self.saveGeometry())
        self._settings.setValue("theme_mode", self._theme_mode)
        self._settings.setValue("last_page", self._page)
        self._settings.sync()
        super().closeEvent(event)

    def finish_workers(self) -> bool:
        """Give running tasks a moment to finish; return whether all of them did."""
        return all(worker.wait(_EXIT_GRACE_MS) for worker in list(self._workers))

    def resizeEvent(self, event: Any) -> None:
        """Keep overlays aligned with the window."""
        super().resizeEvent(event)
        self._place_toast()

    def _show_toast(self, message: str, kind: str = "info", duration_ms: int = 3500) -> None:
        if self._toast is not None:
            self._toast.hide()
            self._toast.deleteLater()
        toast = Toast(self, message, kind=kind, duration_ms=duration_ms)
        toast.destroyed.connect(partial(self._forget_toast, toast))
        self._toast = toast
        self._place_toast()
        toast.show()

    def _forget_toast(self, toast: Toast) -> None:
        if self._toast is toast:
            self._toast = None

    def _place_toast(self) -> None:
        if self._toast is not None:
            # The free area in the header, where nothing clickable gets covered.
            self._toast.move(self.width() - self._toast.width() - 28, 14)

    # -- sidebar ----------------------------------------------------------------------------

    def _build_sidebar(self) -> QWidget:
        sidebar = QFrame()
        sidebar.setObjectName("sidebarFrame")
        sidebar.setFixedWidth(224)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 22, 0, 14)
        layout.setSpacing(0)

        header = QHBoxLayout()
        header.setContentsMargins(18, 0, 18, 0)
        header.setSpacing(10)
        header.addWidget(svg_icon("logo_app", 36, theme.LIGHT["railText"]))
        titles = QVBoxLayout()
        titles.setSpacing(2)
        titles.addWidget(_label(t("app.title"), "sidebarTitle"))
        titles.addWidget(_label(t("app.tagline"), "sidebarSubtitle"))
        header.addLayout(titles, 1)
        layout.addLayout(header)
        layout.addSpacing(16)
        rule = QFrame()
        rule.setObjectName("sidebarRule")
        rule.setFixedHeight(1)
        layout.addWidget(rule)
        layout.addSpacing(14)

        self._nav_buttons: dict[str, QPushButton] = {}
        for number, page in enumerate(_PAGES, start=1):
            key = QKeySequence(f"Ctrl+{number}").toString(QKeySequence.SequenceFormat.NativeText)
            button = self._build_nav_button(_PAGE_ICONS.get(page, page), t(f"nav.{page}"))
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setToolTip(t(f"nav.{page}_hint", shortcut=key))
            button.clicked.connect(partial(self._select_page, page))
            self._nav_buttons[page] = button
            layout.addWidget(button)
        layout.addStretch()

        self._theme_btn = self._build_nav_button("sun", "")
        self._theme_btn.clicked.connect(self._cycle_theme)
        layout.addWidget(self._theme_btn)
        self._update_theme_button()
        settings_btn = self._build_nav_button("settings", t("nav.settings"))
        settings_btn.clicked.connect(self._open_settings)
        layout.addWidget(settings_btn)
        return sidebar

    @staticmethod
    def _build_nav_button(icon: str, text: str) -> QPushButton:
        button = QPushButton()
        KesselWindow._set_nav_text(button, text)
        button.setObjectName("navAction")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setIcon(button_icon(icon, theme.LIGHT["railIcon"], theme.LIGHT["railText"]))
        button.setIconSize(QSize(18, 18))
        return button

    @staticmethod
    def _set_nav_text(button: QPushButton, text: str) -> None:
        # Qt offers no setting for the gap between icon and text.
        button.setText(f"  {text}")
        button.setAccessibleName(text)

    def _cycle_theme(self) -> None:
        position = _THEME_MODES.index(self._theme_mode)
        self._theme_mode = _THEME_MODES[(position + 1) % len(_THEME_MODES)]
        self._settings.setValue("theme_mode", self._theme_mode)
        self._apply_theme(_is_dark(self._theme_mode))

    def _on_system_theme_changed(self, _scheme: Qt.ColorScheme) -> None:
        if self._theme_mode == "system":
            self._apply_theme(_system_prefers_dark())

    def _apply_theme(self, dark: bool) -> None:
        self._dark = dark
        self._update_theme_button()
        self._reset_mic_button()
        self._update_tab_icons()
        self._map.set_dark(dark)
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(theme.stylesheet(dark))

    def _update_theme_button(self) -> None:
        label = t(f"nav.theme_{self._theme_mode}")
        self._set_nav_text(self._theme_btn, label)
        self._theme_btn.setToolTip(t("nav.theme_cycle", mode=label))
        self._theme_btn.setIcon(
            button_icon(
                "moon" if self._dark else "sun", theme.LIGHT["railIcon"], theme.LIGHT["railText"]
            )
        )

    # -- pages ------------------------------------------------------------------------------

    def _build_main(self) -> QWidget:
        widget = QWidget()
        widget.setObjectName("mainContent")
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        header = QFrame()
        header.setObjectName("headerFrame")
        header.setFixedHeight(84)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(28, 12, 28, 12)
        header_layout.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self._page_title = _label("", "headerPageTitle")
        self._page_subtitle = _label("", "headerPageSubtitle")
        titles.addWidget(self._page_title)
        titles.addWidget(self._page_subtitle)
        header_layout.addLayout(titles)
        header_layout.addStretch()
        self._activity_label = _label("", "statusLabel")
        self._activity_spinner = self._build_spinner()
        header_layout.addWidget(self._activity_label)
        header_layout.addWidget(self._activity_spinner)
        self._cancel_btn = _button(t("import.cancel"), self._cancel_imports, "ghost")
        header_layout.addWidget(self._cancel_btn)
        self._set_activity("")
        layout.addWidget(header)

        self._stack = QStackedWidget()
        builders = {
            "add": self._build_add_page,
            "search": self._build_search_page,
            "topics": self._build_topics_page,
            "map": self._build_map_page,
            "library": self._build_library_page,
            "chat": self._build_chat_page,
        }
        for page in _PAGES:
            self._stack.addWidget(builders[page]())
        layout.addWidget(self._stack, 1)
        return widget

    def _select_page(self, page: str, *_: object) -> None:
        self._page = page
        self._page_title.setText(t(f"header.{page}"))
        self._page_subtitle.setText(t(f"header.{page}_sub"))
        self._stack.setCurrentIndex(_PAGES.index(page))
        for key, button in self._nav_buttons.items():
            button.setChecked(key == page)
        self._refresh_page()
        if page == "search":
            self._search_input.setFocus()
        elif page == "chat":
            self._chat_input.setFocus()

    def _refresh_page(self) -> None:
        if self._page in ("topics", "search"):
            self._run("topics", self._show_topics)
        elif self._page == "map":
            self._run("map", self._show_map)
        elif self._page == "library":
            self._run("library", self._show_library)

    def _set_activity(self, text: str) -> None:
        """Show what Kessel is doing in the background."""
        self._activity_label.setText(text)
        self._activity_label.setVisible(bool(text))
        self._activity_spinner.setVisible(bool(text))

    @staticmethod
    def _page_layout(page: QWidget) -> QVBoxLayout:
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        return layout

    @staticmethod
    def _build_scroll_list() -> tuple[QScrollArea, QVBoxLayout]:
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(10)
        layout.addStretch()
        area.setWidget(container)
        return area, layout

    @staticmethod
    def _build_spinner() -> QFrame:
        """Bubbling dots: the pot simmers while Kessel works."""
        frame = QFrame()
        frame.setFixedSize(64, 28)
        for i in range(3):
            dot = QLabel(frame)
            dot.setFixedSize(8, 8)
            dot.setObjectName("spinnerDot")
            dot.move(8 + i * 20, 10)
            if prefers_reduced_motion():
                continue
            animation = QPropertyAnimation(dot, b"pos", frame)
            animation.setDuration(1200)
            animation.setKeyValueAt(0, QPoint(dot.x(), 14))
            animation.setKeyValueAt(0.5, QPoint(dot.x(), 4))
            animation.setKeyValueAt(1, QPoint(dot.x(), 14))
            animation.setEasingCurve(QEasingCurve.Type.InOutSine)
            animation.setLoopCount(-1)
            animation.start()
            animation.setCurrentTime(i * 200)
        return frame

    def _build_empty_state(self, title: str, subtitle: str, add_button: bool = False) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.setSpacing(10)
        layout.addWidget(self._build_spinner(), alignment=Qt.AlignmentFlag.AlignCenter)
        for text, name in ((title, "emptyTitle"), (subtitle, "emptySubtitle")):
            layout.addWidget(_label(text, name), alignment=Qt.AlignmentFlag.AlignCenter)
        if add_button:
            layout.addSpacing(6)
            button = _button(t("topics.add_content"), partial(self._select_page, "add"))
            layout.addWidget(button, alignment=Qt.AlignmentFlag.AlignCenter)
        return widget

    # -- add --------------------------------------------------------------------------------

    def _build_add_page(self) -> QWidget:
        page = QWidget()
        layout = self._page_layout(page)
        self._tabs = QTabWidget()
        self._tabs.setObjectName("addTabs")
        self._tabs.addTab(self._build_text_tab(), t("add.tab_text"))
        self._tabs.addTab(self._build_url_tab(), t("add.tab_url"))
        self._tabs.addTab(self._build_file_tab(), t("add.tab_file"))
        for index, name in enumerate(("text", "url", "file")):
            self._tabs.setTabToolTip(index, t(f"add.tab_{name}_tooltip"))
        self._update_tab_icons()
        layout.addWidget(self._tabs, 1)
        return page

    def _update_tab_icons(self) -> None:
        for index, name in enumerate(("text", "url", "file")):
            icon = button_icon(name, self._colors["textMuted"], self._colors["accent"])
            self._tabs.setTabIcon(index, icon)

    def _build_text_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 20, 0, 0)
        layout.setSpacing(12)
        self._add_text = QTextEdit()
        self._add_text.setAcceptRichText(False)
        self._add_text.setPlaceholderText(t("add.placeholder"))
        layout.addWidget(self._add_text, 1)
        self._add_btn = _button(t("add.save"), self._on_add_text)
        layout.addWidget(self._add_btn, alignment=Qt.AlignmentFlag.AlignRight)
        return tab

    def _build_url_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 20, 0, 0)
        layout.setSpacing(12)
        row = QHBoxLayout()
        row.setSpacing(10)
        self._url_input = QLineEdit()
        self._url_input.setPlaceholderText(t("url.placeholder"))
        self._url_input.returnPressed.connect(self._on_ingest_url)
        row.addWidget(self._url_input, 1)
        self._url_btn = _button(t("url.import"), self._on_ingest_url)
        row.addWidget(self._url_btn)
        layout.addLayout(row)
        layout.addWidget(_label(t("add.tab_url_tooltip"), "hintLabel", wrap=True))
        layout.addStretch()
        return tab

    def _build_file_tab(self) -> QWidget:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 20, 0, 0)
        zone = QFrame()
        zone.setObjectName("fileDropZone")
        zone_layout = QVBoxLayout(zone)
        zone_layout.setSpacing(12)
        zone_layout.addStretch()
        centered = Qt.AlignmentFlag.AlignCenter
        zone_layout.addWidget(
            svg_icon("upload", 40, self._colors["textSubtle"]), alignment=centered
        )
        zone_layout.addWidget(_label(t("add.drop_title"), "sectionTitle"), alignment=centered)
        zone_layout.addWidget(_label(t("file.hint"), "hintLabel"), alignment=centered)
        zone_layout.addSpacing(8)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self._file_buttons = [
            _button(t("file.choose_file"), self._choose_files, "secondary"),
            _button(t("file.choose_folder"), self._choose_folder, "secondary"),
        ]
        buttons.addStretch()
        for button in self._file_buttons:
            buttons.addWidget(button)
        buttons.addStretch()
        zone_layout.addLayout(buttons)
        zone_layout.addStretch()
        layout.addWidget(zone, 1)
        return tab

    def _run_import(self, task: str, on_success: Callable[[Any], object], **kwargs: Any) -> None:
        worker = Worker(task, **kwargs)
        worker.cancelled.connect(self._on_import_cancelled)
        worker.finished.connect(partial(self._on_import_ended, worker))
        self._imports.append(worker)
        self._show_import_state()
        self._start(worker, on_success, self._on_import_failed)

    def _show_import_state(self) -> None:
        for button in (self._add_btn, self._url_btn, *self._file_buttons):
            button.setEnabled(not self._imports)
        can_cancel = any(not worker.cancel_requested for worker in self._imports)
        self._cancel_btn.setVisible(can_cancel)
        busy = t("chat.thinking") if can_cancel else t("import.cancelling")
        self._set_activity(busy if self._imports else "")

    def _cancel_imports(self) -> None:
        """Stop all imports at their next step; what they have stored so far is kept."""
        for worker in self._imports:
            worker.cancel()
        self._show_import_state()

    def _on_import_cancelled(self, summary: ImportSummary) -> None:
        total = self._cancelled or ImportSummary()
        total.saved += summary.saved
        total.errors += summary.errors
        self._cancelled = total

    def _on_import_ended(self, worker: Worker) -> None:
        self._imports.remove(worker)
        self._show_import_state()
        stopping = any(other.cancel_requested for other in self._imports)
        if self._cancelled is not None and not stopping:
            summary, self._cancelled = self._cancelled, None
            lines = [t("toast.import_cancelled")]
            if summary.saved:
                lines.append(tn("toast.saved", summary.saved))
            self._show_toast("\n".join([*lines, *summary.errors[:3]]), duration_ms=8000)
            self._refresh_page()

    def _on_add_text(self) -> None:
        text = self._add_text.toPlainText().strip()
        if not text:
            return
        self._run_import("add", partial(self._on_text_saved, text), text=text)

    def _on_text_saved(self, text: str, count: int) -> None:
        # The note stays in the editor until it is stored, so an error never loses it.
        if self._add_text.toPlainText().strip() == text:
            self._add_text.clear()
        self._on_saved(count)

    def _on_ingest_url(self) -> None:
        url = self._url_input.text().strip()
        if url and "://" not in url:
            url = f"https://{url}"
        if not is_url(url):
            self._show_toast(t("toast.invalid_url"), kind="error")
            return
        self._import_url(url)

    def _import_url(self, url: str) -> None:
        self._run_import("ingest_url", self._on_url_saved, url=url)

    def _on_url_saved(self, count: int) -> None:
        self._url_input.clear()
        self._on_saved(count)

    def _on_saved(self, count: int) -> None:
        message = tn("toast.saved", count) if count else t("toast.unchanged")
        self._show_toast(message, kind="success" if count else "info")
        self._refresh_page()

    def _on_import_failed(self, message: str) -> None:
        self._show_toast(message, kind="error", duration_ms=8000)

    def _choose_files(self) -> None:
        files, _ = QFileDialog.getOpenFileNames(
            self, t("file.choose_file"), "", t("file.dialog_filter")
        )
        self._import_paths([Path(file) for file in files])

    def _choose_folder(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, t("file.choose_folder"))
        if folder:
            self._import_paths([Path(folder)])

    def _import_paths(self, paths: list[Path]) -> None:
        if paths:
            self._run_import("ingest", self._on_files_saved, paths=paths)

    def _on_files_saved(self, summary: ImportSummary) -> None:
        message = t(
            "toast.ingest_summary",
            count=summary.saved,
            skipped=summary.skipped,
            errors=len(summary.errors),
        )
        if summary.errors:
            message = "\n".join([message, *summary.errors[:3]])
        self._show_toast(
            message,
            kind="error" if summary.errors else "success",
            duration_ms=10000 if summary.errors else 3500,
        )
        self._refresh_page()

    def dragEnterEvent(self, event: Any) -> None:
        """Accept files, folders and links."""
        if event.mimeData().hasUrls():
            central = self.centralWidget()
            self._drop_overlay.setGeometry(central.rect().adjusted(12, 12, -12, -12))
            self._drop_overlay.raise_()
            self._drop_overlay.show()
            event.acceptProposedAction()

    def dragLeaveEvent(self, event: Any) -> None:
        """Hide the drop hint."""
        self._drop_overlay.hide()

    def dropEvent(self, event: Any) -> None:
        """Import everything that was dropped."""
        self._drop_overlay.hide()
        urls = event.mimeData().urls()
        self._import_paths([Path(url.toLocalFile()) for url in urls if url.isLocalFile()])
        for url in urls:
            if is_url(url.toString()):
                self._import_url(url.toString())
        event.acceptProposedAction()

    # -- search -----------------------------------------------------------------------------

    def _build_search_page(self) -> QWidget:
        page = QWidget()
        layout = self._page_layout(page)
        row = QHBoxLayout()
        row.setSpacing(10)
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText(t("search.placeholder"))
        self._search_input.setClearButtonEnabled(True)
        self._search_input.returnPressed.connect(self._on_search)
        row.addWidget(self._search_input, 1)
        self._search_bucket = QComboBox()
        self._search_bucket.setFixedWidth(220)
        self._search_bucket.addItem(t("search.filter_topics"), "")
        self._search_bucket.currentIndexChanged.connect(self._on_search)
        row.addWidget(self._search_bucket)
        self._search_btn = _button(t("search.button"), self._on_search)
        row.addWidget(self._search_btn)
        layout.addLayout(row)

        self._search_count = _label("", "hintLabel")
        layout.addWidget(self._search_count)
        self._search_scroll, self._search_results = self._build_scroll_list()
        layout.addWidget(self._search_scroll, 1)
        self._search_empty = self._build_empty_state(t("search.empty_title"), t("search.empty_sub"))
        layout.addWidget(self._search_empty, 1)
        self._search_nothing = self._build_empty_state(
            t("search.no_results"), t("search.no_results_sub")
        )
        layout.addWidget(self._search_nothing, 1)
        self._show_search_state(self._search_empty)
        return page

    def _show_search_state(self, visible: QWidget) -> None:
        for widget in (self._search_scroll, self._search_empty, self._search_nothing):
            widget.setVisible(widget is visible)
        self._search_count.setVisible(visible is self._search_scroll)

    def _on_search(self, *_: object) -> None:
        query = self._search_input.text().strip()
        bucket = self._search_bucket.currentData() or None
        if not query and not bucket:
            self._show_search_state(self._search_empty)
            return
        self._search_btn.setEnabled(False)
        self._run("search", self._show_results, self._on_search_failed, query=query, bucket=bucket)

    def _on_search_failed(self, message: str) -> None:
        self._search_btn.setEnabled(True)
        self._show_toast(message, kind="error", duration_ms=8000)

    def _show_results(self, results: list[SearchResult]) -> None:
        self._search_btn.setEnabled(True)
        _clear_layout(self._search_results, keep=1)
        if not results:
            self._show_search_state(self._search_nothing)
            return
        for result in results:
            self._search_results.insertWidget(
                self._search_results.count() - 1, self._build_result_card(result)
            )
        self._search_count.setText(tn("search.results_count", len(results)))
        self._search_scroll.verticalScrollBar().setValue(0)
        self._show_search_state(self._search_scroll)

    def _clickable_card(self, name: str, on_click: Callable[[], object]) -> QFrame:
        card = QFrame()
        card.setObjectName(name)
        card.setCursor(Qt.CursorShape.PointingHandCursor)
        card.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        card.setProperty("on_click", on_click)
        card.installEventFilter(self)
        return card

    def _build_result_card(self, result: SearchResult) -> QFrame:
        chunk = result.chunk
        content = chunk.content
        # Markdown headings lose their markers, because the preview is a single paragraph.
        preview_text = " ".join(re.sub(r"(?m)^#+\s+", "", content).split())
        is_long = len(preview_text) > _PREVIEW_CHARS
        shortened = f"{preview_text[:_PREVIEW_CHARS]}…" if is_long else preview_text

        card = self._clickable_card("resultCard", partial(self._open_source, chunk))
        card.setAccessibleName(f"{display_source_name(chunk.source)}: {shortened}")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)

        top = QHBoxLayout()
        top.setSpacing(10)
        source = _label(display_source_name(chunk.source), "resultSource")
        source.setToolTip(_source_location(chunk.source))
        top.addWidget(source)
        if chunk.bucket:
            top.addWidget(_label(chunk.bucket, "topicBadge"))
        top.addStretch()
        if result.score:
            top.addWidget(self._build_relevance(result.score))
        layout.addLayout(top)

        preview = _label(shortened, "resultPreview", wrap=True)
        layout.addWidget(preview)
        if is_long:
            toggle = QPushButton(t("expand.more"))
            toggle.setObjectName("expandToggle")
            toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle.setCheckable(True)

            def expand(expanded: bool) -> None:
                preview.setText(content if expanded else shortened)
                toggle.setText(t("expand.less" if expanded else "expand.more"))

            toggle.toggled.connect(expand)
            layout.addWidget(toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        return card

    @staticmethod
    def _build_relevance(score: float) -> QWidget:
        percent = max(0, min(100, round(score * 100)))
        widget = QWidget()
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        track = QFrame()
        track.setObjectName("relevanceTrack")
        track.setFixedSize(72, 4)
        fill = QFrame(track)
        fill.setObjectName("relevanceFill")
        fill.setGeometry(0, 0, round(72 * percent / 100), 4)
        layout.addWidget(track)
        label = _label(f"{percent} %", "topicCount")
        theme.set_tabular_nums(label)
        layout.addWidget(label)
        return widget

    def _open_source(self, chunk: DocumentChunk) -> None:
        """Open the original, or show the stored text if there is none."""
        if is_url(chunk.source):
            QDesktopServices.openUrl(QUrl(chunk.source))
        elif Path(chunk.source).is_absolute() and Path(chunk.source).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(chunk.source))
        else:
            self._show_section(chunk.source, chunk.index, chunk.content)

    # -- topics and map ---------------------------------------------------------------------

    def _build_topics_page(self) -> QWidget:
        page = QWidget()
        layout = self._page_layout(page)
        self._topics_toolbar = QWidget()
        row = QHBoxLayout(self._topics_toolbar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self._topic_filter = QLineEdit()
        self._topic_filter.setPlaceholderText(t("topics.placeholder"))
        self._topic_filter.setClearButtonEnabled(True)
        self._topic_filter.textChanged.connect(self._filter_topics)
        row.addWidget(self._topic_filter, 1)
        self._refine_btn = _button(t("topics.refine"), self._on_refine_topics, "secondary")
        self._refine_btn.setToolTip(t("topics.refine_hint"))
        row.addWidget(self._refine_btn)
        layout.addWidget(self._topics_toolbar)
        self._topics_scroll, self._topics_list = self._build_scroll_list()
        layout.addWidget(self._topics_scroll, 1)
        self._topics_empty = self._build_empty_state(
            t("topics.empty_title"), t("topics.empty_sub"), add_button=True
        )
        layout.addWidget(self._topics_empty, 1)
        return page

    def _show_topics(self, topics: dict[str, int]) -> None:
        self._topics = topics
        for widget in (self._topics_toolbar, self._topics_scroll):
            widget.setVisible(bool(topics))
        self._topics_empty.setVisible(not topics)
        self._filter_topics()

        with QSignalBlocker(self._search_bucket):
            current = self._search_bucket.currentData()
            self._search_bucket.clear()
            self._search_bucket.addItem(t("search.filter_topics"), "")
            for name in sorted(topics):
                self._search_bucket.addItem(name, name)
            self._search_bucket.setCurrentIndex(max(0, self._search_bucket.findData(current)))

    def _filter_topics(self, *_: object) -> None:
        _clear_layout(self._topics_list, keep=1)
        needle = self._topic_filter.text().strip().lower()
        for name, count in self._topics.items():
            if needle in name.lower():
                card = self._clickable_card("topicCard", partial(self._open_topic, name))
                card.setAccessibleName(f"{name}, {tn('library.chunks', count)}")
                row = QHBoxLayout(card)
                row.setContentsMargins(18, 14, 18, 14)
                row.addWidget(_label(name, "topicName"), 1)
                row.addWidget(_label(tn("library.chunks", count), "topicCount"))
                self._topics_list.insertWidget(self._topics_list.count() - 1, card)

    def _open_topic(self, name: str) -> None:
        """Browse everything stored under a topic."""
        with QSignalBlocker(self._search_bucket):
            if self._search_bucket.findData(name) < 0:
                self._search_bucket.addItem(name, name)
            self._search_bucket.setCurrentIndex(self._search_bucket.findData(name))
        self._search_input.clear()
        self._select_page("search")
        self._on_search()

    def _on_refine_topics(self) -> None:
        self._refine_btn.setEnabled(False)
        self._set_activity(t("topics.refining"))
        self._run("refine_buckets", self._on_topics_refined, self._on_refine_failed)

    def _on_topics_refined(self, renamed: dict[str, str]) -> None:
        self._refine_btn.setEnabled(True)
        self._set_activity("")
        self._show_toast(t("toast.refined", count=len(renamed)), kind="success")
        self._refresh_page()

    def _on_refine_failed(self, message: str) -> None:
        self._refine_btn.setEnabled(True)
        self._on_background_failed(message)

    def _build_map_page(self) -> QWidget:
        page = QWidget()
        layout = self._page_layout(page)
        self._map = TopicMap()
        self._map.set_dark(self._dark)
        self._map.topic_clicked.connect(self._open_topic)
        layout.addWidget(self._map, 1)
        self._map_empty = self._build_empty_state(
            t("topics.empty_title"), t("topics.empty_sub"), add_button=True
        )
        layout.addWidget(self._map_empty, 1)
        return page

    def _show_map(self, points: list[Any]) -> None:
        self._map.setVisible(bool(points))
        self._map_empty.setVisible(not points)
        self._map.set_points(points)

    # -- library ----------------------------------------------------------------------------

    def _build_library_page(self) -> QWidget:
        page = QWidget()
        layout = self._page_layout(page)
        self._library_filter = QLineEdit()
        self._library_filter.setPlaceholderText(t("library.placeholder"))
        self._library_filter.setClearButtonEnabled(True)
        self._library_filter.textChanged.connect(self._filter_library)
        layout.addWidget(self._library_filter)
        self._library_scroll, self._library_list = self._build_scroll_list()
        layout.addWidget(self._library_scroll, 1)
        self._library_empty = self._build_empty_state(
            t("library.empty_title"), t("library.empty_sub"), add_button=True
        )
        layout.addWidget(self._library_empty, 1)
        return page

    def _show_library(self, sources: list[tuple[str, int]]) -> None:
        self._library = sorted(sources, key=lambda item: display_source_name(item[0]).casefold())
        for widget in (self._library_filter, self._library_scroll):
            widget.setVisible(bool(sources))
        self._library_empty.setVisible(not sources)
        self._filter_library()

    def _filter_library(self, *_: object) -> None:
        _clear_layout(self._library_list, keep=1)
        needle = self._library_filter.text().strip().lower()
        for source, count in self._library:
            if needle in source.lower():
                self._library_list.insertWidget(
                    self._library_list.count() - 1, self._build_library_row(source, count)
                )

    def _build_library_row(self, source: str, count: int) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(18, 12, 12, 12)
        layout.setSpacing(8)

        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(_label(display_source_name(source), "resultSource", wrap=True))
        location = _source_location(source)
        details = _label(
            " · ".join(part for part in (tn("library.chunks", count), location) if part),
            "topicCount",
        )
        details.setToolTip(location)
        # Long paths are cut off at the edge instead of widening the window.
        details.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        texts.addWidget(details)
        layout.addLayout(texts, 1)

        if is_url(source) or (Path(source).is_absolute() and Path(source).exists()):
            layout.addWidget(
                _button(t("library.reingest"), partial(self._on_reingest, source), "ghost")
            )
        layout.addWidget(_button(t("library.delete"), partial(self._on_delete, source), "ghost"))
        return card

    def _confirm(self, title: str, question: str) -> bool:
        reply = QMessageBox.question(
            self,
            title,
            question,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def _on_reingest(self, source: str) -> None:
        self._run_import("reingest", self._on_saved, source=source)

    def _on_delete(self, source: str) -> None:
        question = t("library.delete_confirm", source=display_source_name(source))
        if self._confirm(t("library.delete"), question):
            self._run("delete", lambda _: self._refresh_page(), source=source)

    # -- chat -------------------------------------------------------------------------------

    def _build_chat_page(self) -> QWidget:
        page = QWidget()
        page_layout = QHBoxLayout(page)
        page_layout.setContentsMargins(28, 24, 28, 24)
        column = QWidget()
        column.setMaximumWidth(720)
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        page_layout.addStretch(1)
        page_layout.addWidget(column, 100)
        page_layout.addStretch(1)

        self._chat_scroll, self._chat_list = self._build_scroll_list()
        # New messages can still grow after insertion, so follow the actual range.
        self._chat_scroll.verticalScrollBar().rangeChanged.connect(
            lambda _low, high: self._chat_scroll.verticalScrollBar().setValue(high)
        )
        layout.addWidget(self._chat_scroll, 1)
        self._chat_empty = self._build_empty_state(t("chat.empty_title"), t("chat.empty_sub"))
        layout.addWidget(self._chat_empty, 1)

        composer = QFrame()
        composer.setObjectName("composerFrame")
        row = QHBoxLayout(composer)
        row.setContentsMargins(6, 6, 6, 6)
        row.setSpacing(6)
        self._chat_input = QTextEdit()
        self._chat_input.setObjectName("chatComposerInput")
        self._chat_input.setAcceptRichText(False)
        self._chat_input.setPlaceholderText(t("chat.placeholder"))
        self._chat_input.installEventFilter(self)
        self._chat_input.textChanged.connect(self._sync_composer)
        row.addWidget(self._chat_input, 1)
        self._mic_btn = QPushButton()
        self._mic_btn.setObjectName("ghost")
        self._mic_btn.setIconSize(QSize(20, 20))
        self._mic_btn.setFixedSize(44, 44)
        self._mic_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._mic_btn.clicked.connect(self._on_mic_clicked)
        self._reset_mic_button()
        row.addWidget(self._mic_btn, alignment=Qt.AlignmentFlag.AlignBottom)
        self._send_btn = _button(t("chat.send"), self._on_chat)
        self._send_btn.setFixedHeight(44)
        row.addWidget(self._send_btn, alignment=Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(composer)

        self._chat_clear_btn = _button(t("chat.clear"), self._on_clear_chat, "ghost")
        layout.addWidget(self._chat_clear_btn, alignment=Qt.AlignmentFlag.AlignLeft)
        self._sync_composer()
        return page

    def _sync_composer(self) -> None:
        """Grow with the text and allow sending only when there is something to send."""
        height = int(self._chat_input.document().size().height()) + 18
        self._chat_input.setFixedHeight(max(44, min(140, height)))
        self._chat_input.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if height > 140
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        has_text = bool(self._chat_input.toPlainText().strip())
        self._send_btn.setEnabled(has_text and not self._chat_busy)

    def eventFilter(self, source: QObject, event: QEvent) -> bool:
        """Send with Return and make cards clickable."""
        if event.type() == QEvent.Type.KeyPress:
            key = event.key()  # type: ignore[attr-defined]
            is_return = key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            if source is self._chat_input:
                shift = event.modifiers() & Qt.KeyboardModifier.ShiftModifier  # type: ignore[attr-defined]
                if is_return and not shift:
                    self._on_chat()
                    return True
            elif (is_return or key == Qt.Key.Key_Space) and source.property("on_click"):
                source.property("on_click")()
                return True
        elif event.type() == QEvent.Type.MouseButtonRelease and source.property("on_click"):
            source.property("on_click")()
            return True
        return super().eventFilter(source, event)

    def _load_chat_history(self) -> None:
        _clear_layout(self._chat_list, keep=1)
        for message in get_messages():
            self._append_message(message["role"], message["content"])
        self._sync_chat_state()

    def _sync_chat_state(self) -> None:
        has_messages = self._chat_list.count() > 1
        self._chat_scroll.setVisible(has_messages)
        self._chat_clear_btn.setVisible(has_messages)
        self._chat_empty.setVisible(not has_messages)

    def _append_row(self, bubble: QWidget, own: bool) -> QHBoxLayout:
        row = QHBoxLayout()
        if own:
            row.addStretch(1)
            row.addWidget(bubble, 4)
        else:
            row.addWidget(bubble, 8)
            row.addStretch(1)
        self._chat_list.insertLayout(self._chat_list.count() - 1, row)
        self._sync_chat_state()
        return row

    def _append_message(self, role: str, content: str) -> None:
        own = role == "user"
        self._append_row(self._build_bubble(content, own), own)

    def _build_bubble(self, content: str, own: bool) -> QFrame:
        bubble = QFrame()
        bubble.setObjectName("chatBubbleUser" if own else "chatBubbleAssistant")
        layout = QVBoxLayout(bubble)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        text = QLabel(markdown_to_html(content if own else strip_markers(content)))
        text.setObjectName("chatBubbleText")
        text.setTextFormat(Qt.TextFormat.RichText)
        text.setWordWrap(True)
        text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(text)
        if own:
            return bubble

        evidence = parse_evidence(content)
        chips: list[QWidget] = [
            self._build_evidence_chip(number, ref) for number, ref in enumerate(evidence, start=1)
        ]
        if not chips:
            chips = [
                _label(display_source_name(source), "sourceChip")
                for source in legacy_sources(content)
            ]
        if chips:
            grid = QGridLayout()
            grid.setSpacing(6)
            for position, chip in enumerate(chips[:_MAX_EVIDENCE_CHIPS]):
                grid.addWidget(chip, position // 2, position % 2)
            grid.setColumnStretch(2, 1)
            layout.addLayout(grid)

        left = Qt.AlignmentFlag.AlignLeft
        if is_general_knowledge(content):
            badge = _label(t("chat.general_knowledge_badge"), "knowledgeBadge")
            layout.addWidget(badge, alignment=left)
        if is_inventory_response(content):
            layout.addWidget(_label(t("chat.inventory_badge"), "knowledgeBadge"), alignment=left)
        question = parse_no_evidence_question(content)
        if question:
            fallback = _button(
                t("chat.use_general_knowledge"), partial(self._on_general, question), "secondary"
            )
            layout.addWidget(fallback, alignment=left)
        return bubble

    def _build_evidence_chip(self, number: int, ref: EvidenceRef) -> QPushButton:
        name = display_source_name(ref.source)
        shortened = name if len(name) <= 34 else f"{name[:33]}…"
        section = t("chat.evidence_section", section=ref.index + 1)
        chip = QPushButton(f"{number}  {shortened} · {section}")
        chip.setObjectName("sourceChip")
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.setToolTip(t("chat.evidence"))
        chip.clicked.connect(partial(self._show_evidence, ref))
        return chip

    def _show_evidence(self, ref: EvidenceRef, *_: object) -> None:
        """Show the stored text behind a citation."""
        chunks = DocumentStore().get_source_chunks(ref.source)
        chunk = next((item for item in chunks if item.id == ref.chunk_id), None)
        text = chunk.content if chunk is not None else t("chat.evidence_missing")
        self._show_section(ref.source, ref.index, text)

    def _show_section(self, source: str, index: int, text: str) -> None:
        name = display_source_name(source)
        dialog = QDialog(self)
        dialog.setWindowTitle(t("chat.evidence_title", source=name))
        dialog.setMinimumSize(620, 420)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(10)
        layout.addWidget(_label(name, "sectionTitle", wrap=True))
        layout.addWidget(_label(t("chat.evidence_section", section=index + 1), "hintLabel"))
        excerpt = QTextEdit()
        excerpt.setReadOnly(True)
        excerpt.setPlainText(text)
        layout.addWidget(excerpt, 1)
        close = _button(t("toast.close"), dialog.accept, "secondary")
        layout.addWidget(close, alignment=Qt.AlignmentFlag.AlignRight)
        dialog.exec()

    def _set_chat_busy(self, busy: bool) -> None:
        self._chat_busy = busy
        self._sync_composer()
        if busy and self._typing_row is None:
            bubble = QFrame()
            bubble.setObjectName("chatBubbleAssistant")
            layout = QHBoxLayout(bubble)
            layout.setContentsMargins(14, 10, 14, 10)
            layout.addWidget(_label(t("chat.thinking"), "typingIndicator"))
            layout.addWidget(self._build_spinner())
            layout.addStretch()
            self._typing_row = self._append_row(bubble, own=False)
        elif not busy and self._typing_row is not None:
            _clear_layout(self._typing_row)
            self._chat_list.removeItem(self._typing_row)
            self._typing_row = None

    def _on_chat(self) -> None:
        question = self._chat_input.toPlainText().strip()
        if not question or self._chat_busy:
            return
        self._append_message("user", question)
        self._chat_input.clear()
        self._set_chat_busy(True)
        self._run("chat", self._on_answer, self._on_chat_failed, question=question)

    def _on_general(self, question: str) -> None:
        """Answer without sources, only after an explicit click."""
        if not self._chat_busy:
            self._set_chat_busy(True)
            self._run("chat_general", self._on_answer, self._on_chat_failed, question=question)

    def _on_answer(self, answer: str) -> None:
        self._set_chat_busy(False)
        self._append_message("assistant", answer)

    def _on_chat_failed(self, message: str) -> None:
        self._set_chat_busy(False)
        self._append_message("assistant", t("chat.error_response"))
        self._show_toast(message, kind="error", duration_ms=8000)

    def _on_clear_chat(self) -> None:
        if self._confirm(t("chat.clear"), t("chat.clear_confirm")):
            clear_history()
            self._load_chat_history()
            self._show_toast(t("toast.history_cleared"))

    # -- voice input ------------------------------------------------------------------------

    def _reset_mic_button(self) -> None:
        recording = self._recorder is not None and self._recorder.is_recording
        icon = "stop" if recording else "mic"
        label = t("chat.microphone_stop" if recording else "chat.microphone")
        self._mic_btn.setIcon(button_icon(icon, self._colors["textMuted"], self._colors["text"]))
        self._mic_btn.setToolTip(label)
        self._mic_btn.setAccessibleName(label)
        self._mic_btn.setEnabled(self._transcriber is None)
        placeholder = "chat.transcribing" if self._transcriber is not None else "chat.placeholder"
        self._chat_input.setPlaceholderText(t("chat.recording" if recording else placeholder))

    def _on_mic_clicked(self) -> None:
        try:
            if self._recorder is None:
                from kessel.audio import AudioRecorder

                self._recorder = AudioRecorder()
            if self._recorder.is_recording:
                self._transcriber = AudioTranscriber(self._recorder.stop())
                self._transcriber.succeeded.connect(self._on_transcribed)
                self._transcriber.failed.connect(self._on_transcription_failed)
                self._transcriber.finished.connect(self._on_transcriber_finished)
                self._transcriber.start()
            else:
                self._recorder.start()
        except Exception as exc:
            self._show_toast(f"{t('chat.microphone_error')}: {exc}", kind="error", duration_ms=8000)
        self._reset_mic_button()

    def _on_transcribed(self, text: str) -> None:
        self._chat_input.setPlainText(f"{self._chat_input.toPlainText()} {text}".strip())

    def _on_transcription_failed(self, message: str) -> None:
        self._show_toast(
            f"{t('chat.transcription_error')}: {message}", kind="error", duration_ms=8000
        )

    def _on_transcriber_finished(self) -> None:
        self._transcriber = None
        self._reset_mic_button()

    # -- dialogs ----------------------------------------------------------------------------

    def _open_omnibox(self) -> None:
        dialog = OmniboxDialog(self)
        action = dialog.action() if dialog.exec() == QDialog.DialogCode.Accepted else None
        if action is None:
            return
        kind, payload = action
        if kind == "ingest_url":
            self._select_page("add")
            self._import_url(payload)
        elif kind == "search":
            self._select_page("search")
            self._search_input.setText(payload)
            self._on_search()
        else:
            self._select_page("chat")
            self._chat_input.setPlainText(payload)
            self._on_chat()

    def _open_settings(self) -> None:
        before = get_settings()
        language = current_language()
        try:
            models = list_models()
        except Exception:
            models = []
        dialog = SettingsDialog(self, models=models)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if dialog.clear_requested:
            self._run("clear", lambda _: self._on_cleared())
        if not accepted:
            return
        if current_language() != language:
            self._build_ui()
            self._select_page(self._page)
        self._show_toast(t("toast.settings_saved"), kind="success")
        if get_settings() != before:
            self._check_health()

    def _on_cleared(self) -> None:
        self._load_chat_history()
        self._refresh_page()
        self._show_toast(t("toast.data_cleared"), kind="success")

    # -- Ollama -----------------------------------------------------------------------------

    def _check_health(self) -> None:
        self._run("health_check", self._on_health)

    def _on_health(self, result: tuple[list[str], str | None, bool]) -> None:
        missing, error, outdated = result
        if missing or error:
            self._show_health_dialog(missing, error)
        elif outdated:
            self._set_activity(t("index.rebuilding"))
            self._run("reindex", self._on_reindexed)

    def _on_reindexed(self, count: int) -> None:
        self._set_activity("")
        self._show_toast(t("index.rebuilt", count=count), kind="success")
        self._refresh_page()

    def _show_health_dialog(self, missing: list[str], error: str | None) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(t("health.title"))
        dialog.setMinimumWidth(460)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(12)
        layout.addWidget(_label(t("health.title"), "sectionTitle"))
        message = (
            t("health.connection_error", error=error)
            if error
            else t("health.missing_models", models=", ".join(missing))
        )
        layout.addWidget(_label(message, "bodyLabel", wrap=True))
        if not error:
            layout.addWidget(_label(t("health.hint"), "hintLabel", wrap=True))
        layout.addSpacing(8)

        actions: list[tuple[str, Callable[[], object]]]
        if error:
            actions = [("health.retry", self._check_health)]
        else:
            actions = [
                ("nav.settings", self._open_settings),
                ("health.pull_models", partial(self._pull_models, missing)),
            ]
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addWidget(_button(t("health.continue_anyway"), dialog.reject, "ghost"))
        buttons.addStretch()
        chosen: list[Callable[[], object]] = []

        def choose(handler: Callable[[], object]) -> None:
            chosen.append(handler)
            dialog.accept()

        for position, (key, handler) in enumerate(actions, start=1):
            name = "" if position == len(actions) else "secondary"
            buttons.addWidget(_button(t(key), partial(choose, handler), name))
        layout.addLayout(buttons)
        dialog.exec()
        if chosen:
            chosen[0]()

    def _pull_models(self, models: list[str]) -> None:
        self._set_activity(t("health.pulling", model=models[0], percent=0))
        self._run("pull_models", self._on_models_pulled, models=models)

    def _on_models_pulled(self, models: list[str]) -> None:
        self._set_activity("")
        self._show_toast(t("health.models_ready", models=", ".join(models)), kind="success")
        self._check_health()

    # -- background work --------------------------------------------------------------------

    def _run(
        self,
        task: str,
        on_success: Callable[[Any], object],
        on_failure: Callable[[str], object] | None = None,
        **kwargs: Any,
    ) -> None:
        """Run a task off the UI thread and hand its outcome back."""
        self._start(Worker(task, **kwargs), on_success, on_failure or self._on_background_failed)

    def _start(
        self,
        worker: Worker,
        on_success: Callable[[Any], object],
        on_failure: Callable[[str], object],
    ) -> None:
        worker.succeeded.connect(on_success)
        worker.failed.connect(on_failure)
        worker.progress.connect(partial(self._on_progress, worker))
        # Keep a reference until the thread has ended; Qt aborts if it is collected earlier.
        worker.finished.connect(partial(self._workers.remove, worker))
        self._workers.append(worker)
        worker.start()

    def _on_progress(self, worker: Worker, text: str) -> None:
        # A message sent just before the user cancelled must not replace "Cancelling".
        if not worker.cancel_requested:
            self._set_activity(text)

    def _on_background_failed(self, message: str) -> None:
        self._set_activity("")
        self._show_toast(message, kind="error", duration_ms=8000)


def run_desktop() -> None:
    """Start the desktop app, or bring a running one to the front."""
    app = QApplication(sys.argv)
    app.setApplicationName("Kessel")
    socket = QLocalSocket()
    socket.connectToServer(_INSTANCE_NAME)
    if socket.waitForConnected(250):
        socket.write(b"activate")
        socket.waitForBytesWritten(250)
        return

    get_settings()
    QLocalServer.removeServer(_INSTANCE_NAME)
    server = QLocalServer()
    server.listen(_INSTANCE_NAME)
    theme.register_fonts()
    app.setFont(theme.app_font())
    app.setWindowIcon(QIcon(str(app_icon_path())))
    mode = _saved_theme_mode(QSettings("kessel", "Kessel"))
    app.setStyleSheet(theme.stylesheet(_is_dark(mode)))
    window = KesselWindow()

    def activate_window() -> None:
        connection = server.nextPendingConnection()
        if connection is not None:
            connection.deleteLater()
        window.show()
        window.raise_()
        window.activateWindow()

    server.newConnection.connect(activate_window)
    window.show()
    code = app.exec()
    server.close()
    if not window.finish_workers():
        # A model call can run for minutes. Writes are recoverable, so do not wait for it.
        os._exit(code)
    sys.exit(code)


if __name__ == "__main__":
    run_desktop()
