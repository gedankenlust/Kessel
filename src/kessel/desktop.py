"""Main window of the Kessel desktop app."""

from __future__ import annotations

import os
import sys
from collections.abc import Callable
from datetime import date
from functools import partial
from pathlib import Path
from typing import Any

from PySide6.QtCore import QByteArray, QEvent, QSettings, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from kessel import theme
from kessel.config import get_settings, reset_settings, save_config
from kessel.dialogs import DocumentDialog, choose_health_action
from kessel.i18n import current_language, t, tn
from kessel.models import DocumentChunk
from kessel.omnibox import OmniboxDialog
from kessel.pages.add import AddPage
from kessel.pages.base import Page, button, label, spinner
from kessel.pages.chat import ChatPage
from kessel.pages.library import LibraryPage
from kessel.pages.search import SearchPage
from kessel.pages.topics import MapPage, TopicsPage
from kessel.settings_dialog import SettingsDialog
from kessel.sync import FolderChanges, is_same_or_inside
from kessel.web import is_url
from kessel.widgets import Toast, app_icon_path, button_icon, svg_icon
from kessel.worker import ImportSummary, Worker

_INSTANCE_NAME = "com.kessel.app"
_THEME_MODES = ("system", "light", "dark")
_PAGES = ("add", "search", "topics", "map", "library", "chat")
_PAGE_ICONS = {"library": "document"}
_EXIT_GRACE_MS = 5000
_SYNC_INTERVAL_MS = 5 * 60 * 1000


def _system_prefers_dark() -> bool:
    """Return the current system color-scheme preference."""
    app = QApplication.instance()
    if not isinstance(app, QApplication):
        return False
    return app.styleHints().colorScheme() == Qt.ColorScheme.Dark


def _set_window_scheme(mode: str) -> None:
    """Give title bars and native dialogs the same scheme as Kessel."""
    schemes = {"light": Qt.ColorScheme.Light, "dark": Qt.ColorScheme.Dark}
    app = QApplication.instance()
    if isinstance(app, QApplication):
        app.styleHints().setColorScheme(schemes.get(mode, Qt.ColorScheme.Unknown))


def _is_dark(mode: str) -> bool:
    """Resolve a theme mode to an effective dark-mode boolean."""
    return _system_prefers_dark() if mode == "system" else mode == "dark"


def _saved_theme_mode(settings: QSettings) -> str:
    mode = str(settings.value("theme_mode", "system"))
    return mode if mode in _THEME_MODES else "system"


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
        self._toast: Toast | None = None
        self._ready = False
        self._looking_for_changes = False
        self._sync_paused = False
        self._sync_errors: set[str] = set()

        geometry = self._settings.value("geometry")
        if not (isinstance(geometry, QByteArray) and self.restoreGeometry(geometry)):
            self.resize(1240, 800)

        saved_page = str(self._settings.value("last_page", "add"))
        self._page = saved_page if saved_page in _PAGES else "add"
        self._build_ui()
        self._setup_shortcuts()

        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.styleHints().colorSchemeChanged.connect(self._on_system_theme_changed)
        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(_SYNC_INTERVAL_MS)
        self._sync_timer.timeout.connect(self.sync_folders)
        self._sync_timer.start()
        QTimer.singleShot(300, self, self._check_health)

    @property
    def colors(self) -> dict[str, str]:
        """The colors of the current theme."""
        return theme.DARK if self._dark else theme.LIGHT

    # -- window -----------------------------------------------------------------------------

    def _build_ui(self) -> None:
        """Create all widgets; called again after a language change."""
        self.add_page = AddPage(self)
        self.search_page = SearchPage(self)
        self.topics_page = TopicsPage(self)
        self.map_page = MapPage(self)
        self.library_page = LibraryPage(self)
        self.chat_page = ChatPage(self)
        self._pages: dict[str, Page] = {
            "add": self.add_page,
            "search": self.search_page,
            "topics": self.topics_page,
            "map": self.map_page,
            "library": self.library_page,
            "chat": self.chat_page,
        }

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
        self._show_import_state()
        self.select_page(self._page)

    def _setup_shortcuts(self) -> None:
        shortcuts: list[tuple[str, Callable[[], object]]] = [
            (f"Ctrl+{number}", partial(self.select_page, page))
            for number, page in enumerate(_PAGES, start=1)
        ]
        shortcuts += [
            ("Ctrl+O", lambda: self.add_page.choose_files()),
            ("Ctrl+Shift+O", lambda: self.add_page.choose_folder()),
            ("Ctrl+N", self._start_chat),
            ("Ctrl+K", self._open_omnibox),
            ("Ctrl+,", self._open_settings),
        ]
        for sequence, handler in shortcuts:
            QShortcut(QKeySequence(sequence), self).activated.connect(handler)

    def _start_chat(self) -> None:
        self.select_page("chat")
        self.chat_page.start_new()

    def changeEvent(self, event: QEvent) -> None:
        """Look into the watched folders when the user comes back to Kessel."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.sync_folders()

    def closeEvent(self, event: Any) -> None:
        """Remember the window state."""
        self._settings.setValue("geometry", self.saveGeometry())
        self._settings.setValue("theme_mode", self._theme_mode)
        self._settings.setValue("last_page", self._page)
        self._settings.sync()
        super().closeEvent(event)

    def finish_workers(self) -> bool:
        """Stop running tasks at their next step; return whether all of them did in time."""
        for worker in self._workers:
            worker.cancel()
        return all(worker.wait(_EXIT_GRACE_MS) for worker in list(self._workers))

    def resizeEvent(self, event: Any) -> None:
        """Keep overlays aligned with the window."""
        super().resizeEvent(event)
        self._place_toast()

    def show_toast(self, message: str, kind: str = "info", duration_ms: int = 3500) -> None:
        """Show a short message."""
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
        titles.addWidget(label(t("app.title"), "sidebarTitle"))
        titles.addWidget(label(t("app.tagline"), "sidebarSubtitle"))
        header.addLayout(titles, 1)
        layout.addLayout(header)
        layout.addSpacing(24)

        self._nav_buttons: dict[str, QPushButton] = {}
        for number, page in enumerate(_PAGES, start=1):
            key = QKeySequence(f"Ctrl+{number}").toString(QKeySequence.SequenceFormat.NativeText)
            button = self._build_nav_button(_PAGE_ICONS.get(page, page), t(f"nav.{page}"))
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setToolTip(t(f"nav.{page}_hint", shortcut=key))
            button.setAutoExclusive(True)
            # Screen readers toggle such a button without ever clicking it.
            button.toggled.connect(partial(self._on_nav_toggled, page))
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
        rail = theme.LIGHT
        button.setIcon(
            button_icon(icon, rail["railIcon"], rail["railText"], checked=rail["railAccent"])
        )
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
        _set_window_scheme(self._theme_mode)
        self._apply_theme(_is_dark(self._theme_mode))

    def _on_system_theme_changed(self, _scheme: Qt.ColorScheme) -> None:
        if self._theme_mode == "system":
            self._apply_theme(_system_prefers_dark())

    def _apply_theme(self, dark: bool) -> None:
        self._dark = dark
        self._update_theme_button()
        app = QApplication.instance()
        if isinstance(app, QApplication):
            app.setStyleSheet(theme.stylesheet(dark))
        for page in self._pages.values():
            page.apply_theme()
        self.refresh()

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
        header.setFixedHeight(96)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(28, 20, 28, 12)
        header_layout.setSpacing(12)
        titles = QVBoxLayout()
        titles.setSpacing(0)
        self._page_title = label("", "headerPageTitle")
        self._page_subtitle = label("", "headerPageSubtitle")
        titles.addWidget(self._page_title)
        titles.addWidget(self._page_subtitle)
        header_layout.addLayout(titles)
        header_layout.addStretch()
        self._activity_label = label("", "statusLabel")
        self._activity_spinner = spinner()
        header_layout.addWidget(self._activity_label)
        header_layout.addWidget(self._activity_spinner)
        self._cancel_btn = button(t("import.cancel"), self._cancel_imports, "ghost")
        header_layout.addWidget(self._cancel_btn)
        self.set_activity("")
        layout.addWidget(header)

        self._stack = QStackedWidget()
        for page in _PAGES:
            self._stack.addWidget(self._pages[page])
        layout.addWidget(self._stack, 1)
        return widget

    def select_page(self, page: str, *_: object) -> None:
        """Switch to a page."""
        self._page = page
        self._page_title.setText(t(f"header.{page}"))
        self._page_subtitle.setText(t(f"header.{page}_sub"))
        self._stack.setCurrentIndex(_PAGES.index(page))
        with QSignalBlocker(self._nav_buttons[page]):
            self._nav_buttons[page].setChecked(True)
        self.refresh()
        self._pages[page].activate()

    def _on_nav_toggled(self, page: str, checked: bool) -> None:
        if checked:
            self.select_page(page)

    def refresh(self) -> None:
        """Reload what the visible page shows."""
        self._pages[self._page].refresh()

    def open_topic(self, name: str) -> None:
        """Browse everything stored under a topic."""
        self.select_page("search")
        self.search_page.show_topic(name)

    def open_document(self, source: str, chunk_id: str = "", *_: object) -> None:
        """Show the stored text of a document, starting at a section."""
        self.run("document", partial(self._show_document, source, chunk_id), source=source)

    def _show_document(self, source: str, chunk_id: str, chunks: list[DocumentChunk]) -> None:
        if not chunks:
            self.show_toast(t("chat.evidence_missing"))
            return
        DocumentDialog(self, source, chunks, self.colors, chunk_id).exec()

    def confirm(self, title: str, question: str) -> bool:
        """Ask before something is lost."""
        reply = QMessageBox.question(
            self,
            title,
            question,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        return reply == QMessageBox.StandardButton.Yes

    def set_activity(self, text: str) -> None:
        """Show what Kessel is doing in the background."""
        self._activity_label.setText(text)
        self._activity_label.setVisible(bool(text))
        self._activity_spinner.setVisible(bool(text))

    # -- imports ----------------------------------------------------------------------------

    def run_import(
        self,
        task: str,
        on_success: Callable[[Any], object],
        on_failure: Callable[[str], object] | None = None,
        **kwargs: Any,
    ) -> None:
        """Run a task that adds content; the user can cancel it in the header."""
        worker = Worker(task, **kwargs)
        worker.cancelled.connect(self._on_import_cancelled)
        worker.finished.connect(partial(self._on_import_ended, worker))
        self._imports.append(worker)
        self._show_import_state()
        self._start(worker, on_success, on_failure or self._on_background_failed)

    def _show_import_state(self) -> None:
        self.add_page.set_enabled(not self._imports)
        can_cancel = any(not worker.cancel_requested for worker in self._imports)
        self._cancel_btn.setVisible(can_cancel)
        busy = t("import.running") if can_cancel else t("import.cancelling")
        self.set_activity(busy if self._imports else "")

    def _cancel_imports(self) -> None:
        """Stop all imports at their next step; what they have stored so far is kept."""
        for worker in self._imports:
            worker.cancel()
            # Otherwise it would start all over within minutes.
            self._sync_paused |= worker.task == "sync"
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
            self.show_toast("\n".join([*lines, *summary.errors[:3]]), duration_ms=8000)
            self.refresh()

    def import_url(self, url: str) -> None:
        """Import a web page."""
        self.run_import("ingest_url", self._on_url_saved, url=url)

    def _on_url_saved(self, count: int) -> None:
        self.add_page.url.clear()
        self.add_page.report_saved(count)

    def import_paths(self, paths: list[Path]) -> None:
        """Import files and folders."""
        if paths:
            self.run_import("ingest", self._on_files_saved, paths=paths)

    def _on_files_saved(self, summary: ImportSummary) -> None:
        message = t(
            "toast.ingest_summary",
            count=summary.saved,
            skipped=summary.skipped,
            errors=len(summary.errors),
        )
        if summary.errors:
            message = "\n".join([message, *summary.errors[:3]])
        self.show_toast(
            message,
            kind="error" if summary.errors else "success",
            duration_ms=10000 if summary.errors else 3500,
        )
        self.refresh()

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
        self.import_paths([Path(url.toLocalFile()) for url in urls if url.isLocalFile()])
        for url in urls:
            if is_url(url.toString()):
                self.import_url(url.toString())
        event.acceptProposedAction()

    # -- watched folders --------------------------------------------------------------------

    def _save_folders(self, folders: list[str]) -> None:
        try:
            save_config(get_settings().model_copy(update={"watched_folders": folders}))
        except OSError as exc:
            self.show_toast(t("settings.save_error", error=exc), kind="error", duration_ms=8000)
        reset_settings()
        self.add_page.show_watched()

    def watch_folder(self, folder: str) -> None:
        """Start to keep a folder in step."""
        folders = get_settings().watched_folders
        if is_same_or_inside(folder, folders):
            self.show_toast(t("watch.covered"))
            return
        # A folder above the ones watched so far takes their place.
        self._sync_paused = False
        self._save_folders([*(f for f in folders if not is_same_or_inside(f, [folder])), folder])
        self.sync_folders()

    def unwatch_folder(self, folder: str, *_: object) -> None:
        """Stop to keep a folder in step."""
        self._save_folders([other for other in get_settings().watched_folders if other != folder])
        self.show_toast(t("watch.stopped"))

    def sync_folders(self) -> None:
        """Look for changes in the watched folders, unless Kessel is busy anyway."""
        folders = get_settings().watched_folders
        busy = self._imports or self._looking_for_changes or self._sync_paused
        if not folders or not self._ready or busy:
            return
        self._looking_for_changes = True
        worker = self.run("find_changes", self._on_changes_found, folders=folders)
        worker.finished.connect(self._on_looked_for_changes)

    def _on_looked_for_changes(self) -> None:
        self._looking_for_changes = False

    def _on_changes_found(self, changes: FolderChanges) -> None:
        if changes and not self._imports:
            self.run_import("sync", self._on_synced, self._on_sync_failed, changes=changes)

    def _new_sync_errors(self, errors: list[str]) -> list[str]:
        """Report a problem that lasts, such as a missing model, only once."""
        new = [error for error in errors if error not in self._sync_errors]
        self._sync_errors = set(errors)
        return new

    def _on_sync_failed(self, message: str) -> None:
        if self._new_sync_errors([message]):
            self.show_toast(message, kind="error", duration_ms=8000)

    def _on_synced(self, summary: ImportSummary) -> None:
        errors = self._new_sync_errors(summary.errors)
        if not (summary.saved or summary.removed or errors):
            return
        message = t("watch.updated", saved=summary.saved, removed=summary.removed)
        self.show_toast(
            "\n".join([message, *errors[:3]]),
            kind="error" if errors else "success",
            duration_ms=10000 if errors else 5000,
        )
        self.refresh()

    # -- dialogs ----------------------------------------------------------------------------

    def _open_omnibox(self) -> None:
        dialog = OmniboxDialog(self)
        action = dialog.action() if dialog.exec() == QDialog.DialogCode.Accepted else None
        if action is None:
            return
        kind, payload = action
        if kind == "ingest_url":
            self.select_page("add")
            self.import_url(payload)
        elif kind == "search":
            self.select_page("search")
            self.search_page.input.setText(payload)
            self.search_page.search()
        else:
            self.select_page("chat")
            self.chat_page.input.setPlainText(payload)
            self.chat_page.ask()

    def _open_settings(self) -> None:
        before = get_settings()
        language = current_language()
        dialog = SettingsDialog(self)
        # Ollama may answer slowly or not at all, so the dialog does not wait for it.
        self.run("models", dialog.set_models, lambda _: None)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if dialog.requested:
            {"backup": self._backup, "restore": self._restore, "clear": self._clear}[
                dialog.requested
            ]()
        if not accepted:
            return
        if current_language() != language:
            self.chat_page.stop()
            self._build_ui()
        self.show_toast(t("toast.settings_saved"), kind="success")
        if get_settings() != before:
            self._check_health()

    def _backup(self) -> None:
        suggestion = Path.home() / f"Kessel {date.today().isoformat()}.zip"
        path, _ = QFileDialog.getSaveFileName(
            self, t("settings.backup"), str(suggestion), t("settings.backup_filter")
        )
        if path:
            self.set_activity(t("backup.saving"))
            self.run("backup", self._on_backed_up, path=Path(path))

    def _on_backed_up(self, count: int) -> None:
        self.set_activity("")
        self.show_toast(t("toast.backup_saved", count=count), kind="success")

    def _restore(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, t("settings.restore"), str(Path.home()), t("settings.backup_filter")
        )
        if path and self.confirm(t("settings.restore"), t("settings.restore_confirm")):
            self.set_activity(t("backup.restoring"))
            self.run("restore", self._on_restored, path=Path(path))

    def _on_restored(self, count: int) -> None:
        self.set_activity("")
        self.chat_page.show_latest()
        self.refresh()
        self.show_toast(t("toast.backup_restored", count=count), kind="success")
        self._check_health()  # The backup may come from another search model.

    def _clear(self) -> None:
        # Watched folders would bring everything back within minutes.
        if get_settings().watched_folders:
            self._save_folders([])
        self.run("clear", self._on_cleared)

    def _on_cleared(self, _: object) -> None:
        self.chat_page.show_latest()
        self.refresh()
        self.show_toast(t("toast.data_cleared"), kind="success")

    # -- Ollama -----------------------------------------------------------------------------

    def _check_health(self) -> None:
        self.run("health_check", self._on_health)

    def _on_health(self, result: tuple[list[str], str | None, bool]) -> None:
        missing, error, outdated = result
        self._ready = not (missing or error or outdated)
        if missing or error:
            action = choose_health_action(self, missing, error)
            if action == "retry":
                self._check_health()
            elif action == "settings":
                self._open_settings()
            elif action == "pull":
                self._pull_models(missing)
        elif outdated:
            self.set_activity(t("index.rebuilding"))
            self.run("reindex", self._on_reindexed)
        else:
            self.sync_folders()

    def _on_reindexed(self, count: int) -> None:
        self.set_activity("")
        self.show_toast(tn("index.rebuilt", count), kind="success")
        self.refresh()
        self._ready = True
        self.sync_folders()

    def _pull_models(self, models: list[str]) -> None:
        self.set_activity(t("health.pulling", model=models[0], percent=0))
        self.run("pull_models", self._on_models_pulled, models=models)

    def _on_models_pulled(self, models: list[str]) -> None:
        self.set_activity("")
        self.show_toast(t("health.models_ready", models=", ".join(models)), kind="success")
        self._check_health()

    # -- background work --------------------------------------------------------------------

    def run(
        self,
        task: str,
        on_success: Callable[[Any], object],
        on_failure: Callable[[str], object] | None = None,
        on_progress: Callable[[str], object] | None = None,
        **kwargs: Any,
    ) -> Worker:
        """Run a task off the UI thread and hand its outcome back."""
        worker = Worker(task, **kwargs)
        self._start(worker, on_success, on_failure or self._on_background_failed, on_progress)
        return worker

    def _start(
        self,
        worker: Worker,
        on_success: Callable[[Any], object],
        on_failure: Callable[[str], object],
        on_progress: Callable[[str], object] | None = None,
    ) -> None:
        worker.succeeded.connect(on_success)
        worker.failed.connect(on_failure)
        worker.progress.connect(on_progress or partial(self._on_progress, worker))
        # Keep a reference until the thread has ended; Qt aborts if it is collected earlier.
        worker.finished.connect(partial(self._workers.remove, worker))
        self._workers.append(worker)
        worker.start()

    def _on_progress(self, worker: Worker, text: str) -> None:
        # A message sent just before the user cancelled must not replace "Cancelling".
        if not worker.cancel_requested:
            self.set_activity(text)

    def _on_background_failed(self, message: str) -> None:
        self.set_activity("")
        self.show_toast(message, kind="error", duration_ms=8000)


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
    _set_window_scheme(mode)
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
