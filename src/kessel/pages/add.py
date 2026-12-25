"""Add notes, web pages, files and watched folders."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from kessel.config import get_settings
from kessel.i18n import t, tn
from kessel.pages.base import Host, Page, button, clear_layout, label
from kessel.web import is_url
from kessel.widgets import button_icon, short_path, svg_icon

_TABS = ("text", "url", "file")


class AddPage(Page):
    """Everything that brings content into Kessel."""

    def __init__(self, host: Host) -> None:
        super().__init__(host)
        self.tabs = QTabWidget()
        self.tabs.setObjectName("addTabs")
        for index, (name, tab) in enumerate(
            zip(_TABS, (self._text_tab(), self._url_tab(), self._file_tab()), strict=True)
        ):
            self.tabs.addTab(tab, t(f"add.tab_{name}"))
            self.tabs.setTabToolTip(index, t(f"add.tab_{name}_tooltip"))
        self.apply_theme()
        self.page_layout().addWidget(self.tabs, 1)

    def apply_theme(self) -> None:
        """Color the tab icons."""
        for index, name in enumerate(_TABS):
            icon = button_icon(name, self.host.colors["textMuted"], self.host.colors["accent"])
            self.tabs.setTabIcon(index, icon)

    def activate(self) -> None:
        """Start typing right away."""
        fields = {0: self.note, 1: self.url}
        fields.get(self.tabs.currentIndex(), self.tabs.tabBar()).setFocus()

    @staticmethod
    def _tab() -> tuple[QWidget, QVBoxLayout]:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 20, 0, 0)
        layout.setSpacing(12)
        return tab, layout

    def _text_tab(self) -> QWidget:
        tab, layout = self._tab()
        self.note = QTextEdit()
        self.note.setAcceptRichText(False)
        self.note.setPlaceholderText(t("add.placeholder"))
        layout.addWidget(self.note, 1)
        self.save_button = button(t("add.save"), self.save_note)
        layout.addWidget(self.save_button, alignment=Qt.AlignmentFlag.AlignRight)
        return tab

    def _url_tab(self) -> QWidget:
        tab, layout = self._tab()
        row = QHBoxLayout()
        row.setSpacing(10)
        self.url = QLineEdit()
        self.url.setPlaceholderText(t("url.placeholder"))
        self.url.returnPressed.connect(self._import_url)
        row.addWidget(self.url, 1)
        self._url_button = button(t("url.import"), self._import_url)
        row.addWidget(self._url_button)
        layout.addLayout(row)
        layout.addWidget(label(t("add.tab_url_tooltip"), "hintLabel", wrap=True))
        layout.addStretch()
        return tab

    def _file_tab(self) -> QWidget:
        tab, layout = self._tab()
        zone = QFrame()
        zone.setObjectName("fileDropZone")
        zone_layout = QVBoxLayout(zone)
        zone_layout.setSpacing(12)
        zone_layout.addStretch()
        center = Qt.AlignmentFlag.AlignCenter
        icon = svg_icon("upload", 40, self.host.colors["textSubtle"])
        zone_layout.addWidget(icon, alignment=center)
        zone_layout.addWidget(label(t("add.drop_title"), "sectionTitle"), alignment=center)
        zone_layout.addWidget(label(t("file.hint"), "hintLabel"), alignment=center)
        zone_layout.addSpacing(8)
        self._file_buttons = [
            button(t("file.choose_file"), self.choose_files, "secondary"),
            button(t("file.choose_folder"), self.choose_folder, "secondary"),
        ]
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch()
        for widget in self._file_buttons:
            buttons.addWidget(widget)
        buttons.addStretch()
        zone_layout.addLayout(buttons)
        zone_layout.addStretch()
        layout.addWidget(zone, 1)

        watched = QFrame()
        watched.setObjectName("card")
        watched_layout = QVBoxLayout(watched)
        watched_layout.setContentsMargins(18, 14, 12, 14)
        watched_layout.setSpacing(6)
        head = QHBoxLayout()
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(t("watch.title"), "resultSource"))
        texts.addWidget(label(t("watch.hint"), "hintLabel", wrap=True))
        head.addLayout(texts, 1)
        head.addWidget(button(t("watch.add"), self._choose_watched, "secondary"))
        watched_layout.addLayout(head)
        self._watched = QVBoxLayout()
        self._watched.setSpacing(0)
        watched_layout.addLayout(self._watched)
        layout.addWidget(watched)
        self.show_watched()
        return tab

    def show_watched(self) -> None:
        """List the watched folders."""
        clear_layout(self._watched)
        for folder in get_settings().watched_folders:
            row = QHBoxLayout()
            missing = not Path(folder).expanduser().is_dir()
            text = t("watch.missing", folder=short_path(folder)) if missing else short_path(folder)
            row.addWidget(label(text, "bodyLabel", wrap=True), 1)
            row.addWidget(
                button(t("watch.remove"), partial(self.host.unwatch_folder, folder), "ghost")
            )
            self._watched.addLayout(row)

    def set_enabled(self, enabled: bool) -> None:
        """Allow one import by hand at a time."""
        for widget in (self.save_button, self._url_button, *self._file_buttons):
            widget.setEnabled(enabled)

    def save_note(self) -> None:
        """Store the text in the editor."""
        text = self.note.toPlainText().strip()
        if text:
            self.host.run_import("add", partial(self._note_saved, text), text=text)

    def _note_saved(self, text: str, count: int) -> None:
        # The note stays in the editor until it is stored, so an error never loses it.
        if self.note.toPlainText().strip() == text:
            self.note.clear()
        self.report_saved(count)

    def _import_url(self) -> None:
        url = self.url.text().strip()
        if url and "://" not in url:
            url = f"https://{url}"
        if not is_url(url):
            self.host.show_toast(t("toast.invalid_url"), kind="error")
            return
        self.host.import_url(url)

    def report_saved(self, count: int) -> None:
        """Tell the user what an import stored."""
        message = tn("toast.saved", count) if count else t("toast.unchanged")
        self.host.show_toast(message, kind="success" if count else "info")
        self.host.refresh()

    def choose_files(self) -> None:
        """Let the user pick files to import."""
        files, _ = QFileDialog.getOpenFileNames(
            self, t("file.choose_file"), "", t("file.dialog_filter")
        )
        self.host.import_paths([Path(file) for file in files])

    def choose_folder(self) -> None:
        """Let the user pick a folder to import once."""
        folder = QFileDialog.getExistingDirectory(self, t("file.choose_folder"))
        if folder:
            self.host.import_paths([Path(folder)])

    def _choose_watched(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, t("watch.add"))
        if folder:
            self.host.watch_folder(folder)
