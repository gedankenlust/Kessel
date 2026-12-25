"""Settings dialog of the desktop app."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from urllib.parse import urlparse

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from kessel.config import get_settings, reset_settings, save_config
from kessel.i18n import set_language, t
from kessel.pages.base import button, label
from kessel.widgets import short_path

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_MODEL_FIELDS = ("chat_model", "embedding_model", "vision_model")


class SettingsDialog(QDialog):
    """Edit the settings, or pick what should happen to the stored data."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("settings.title"))
        self.setMinimumSize(560, 640)
        self._settings = get_settings()
        self.requested = ""  # "backup", "restore" or "clear", for the window to carry out

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(16)
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_general(), t("settings.tab_general"))
        self.tabs.addTab(self._build_models(), t("settings.tab_models"))
        self.tabs.addTab(self._build_data(), t("settings.tab_data"))
        layout.addWidget(self.tabs, 1)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch()
        buttons.addWidget(self._button("settings.cancel", self.reject))
        save = button(t("settings.save"), self._save)
        save.setDefault(True)
        buttons.addWidget(save)
        layout.addLayout(buttons)

    @staticmethod
    def _button(key: str, on_click: Callable[[], object], name: str = "secondary") -> QPushButton:
        widget = button(t(key), on_click, name)
        widget.setAutoDefault(False)
        return widget

    @staticmethod
    def _tab() -> tuple[QWidget, QVBoxLayout]:
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(0, 16, 0, 0)
        layout.setSpacing(6)
        return tab, layout

    @staticmethod
    def _add_field(layout: QVBoxLayout, key: str, widget: QWidget, hint: str = "") -> None:
        name = label(t(key), "fieldLabel")
        name.setBuddy(widget)
        layout.addWidget(name)
        layout.addWidget(widget)
        if hint:
            layout.addWidget(label(t(hint), "hintLabel", wrap=True))
        layout.addSpacing(10)

    def _build_general(self) -> QWidget:
        tab, layout = self._tab()
        self._language = QComboBox()
        self._language.addItem("English", "en")
        self._language.addItem("Deutsch", "de")
        self._language.setCurrentIndex(max(0, self._language.findData(self._settings.language)))
        self._add_field(layout, "settings.language", self._language)

        self._ollama_url = QLineEdit(self._settings.ollama_url)
        self._ollama_url.textChanged.connect(self._update_ollama_warning)
        self._add_field(layout, "settings.ollama_url", self._ollama_url)
        self._ollama_warning = label(t("settings.remote_ollama_warning"), "errorLabel", wrap=True)
        layout.addWidget(self._ollama_warning)
        self._update_ollama_warning(self._ollama_url.text())

        self._chunk_size = QSpinBox()
        self._chunk_size.setRange(128, 4000)
        self._chunk_size.setSingleStep(100)
        self._chunk_size.setValue(self._settings.chunk_size)
        self._add_field(layout, "settings.chunk_size", self._chunk_size, "settings.chunk_size_hint")
        layout.addStretch()
        return tab

    def _build_models(self) -> QWidget:
        tab, layout = self._tab()
        self._models: dict[str, QComboBox] = {}
        for field in _MODEL_FIELDS:
            box = QComboBox()
            box.setEditable(True)
            box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            box.setCurrentText(getattr(self._settings, field))
            self._models[field] = box
            self._add_field(layout, f"settings.{field}", box, f"settings.{field}_hint")
        layout.addStretch()
        return tab

    def set_models(self, models: list[str]) -> None:
        """Offer the installed models once Ollama has answered."""
        for box in self._models.values():
            text = box.currentText()
            box.clear()
            box.addItems(models)
            box.setCurrentText(text)

    def _build_data(self) -> QWidget:
        tab, layout = self._tab()
        layout.setSpacing(12)
        layout.addWidget(
            self._data_card(
                "settings.data_folder",
                short_path(str(self._settings.data_dir)),
                self._button("settings.open_data_folder", self._open_data_folder),
            )
        )
        layout.addWidget(
            self._data_card(
                "settings.backup_title",
                t("settings.backup_hint"),
                self._button("settings.restore", partial(self._request, "restore"), "ghost"),
                self._button("settings.backup", partial(self._request, "backup")),
            )
        )
        layout.addWidget(
            self._data_card(
                "settings.clear_all",
                t("settings.clear_hint"),
                self._button("settings.clear", self._request_clear, "dangerOutline"),
            )
        )
        layout.addStretch()
        return tab

    @staticmethod
    def _data_card(title: str, hint: str, *buttons: QPushButton) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 14, 14)
        layout.setSpacing(6)
        layout.addWidget(label(t(title), "resultSource"))
        layout.addWidget(label(hint, "hintLabel", wrap=True))
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch()
        for widget in buttons:
            row.addWidget(widget)
        layout.addLayout(row)
        return card

    def _save(self) -> None:
        texts = {field: box.currentText() for field, box in self._models.items()}
        texts["ollama_url"] = self._ollama_url.text()
        changes: dict[str, object] = {
            field: text.strip() for field, text in texts.items() if text.strip()
        }
        changes["chunk_size"] = self._chunk_size.value()
        changes["language"] = self._language.currentData()
        try:
            save_config(self._settings.model_copy(update=changes))
        except OSError as exc:
            QMessageBox.critical(self, t("dialog.error"), t("settings.save_error", error=exc))
            return
        reset_settings()
        set_language(get_settings().language)
        self.accept()

    def _update_ollama_warning(self, text: str) -> None:
        host = (urlparse(text).hostname or "").lower()
        self._ollama_warning.setVisible(host not in _LOCAL_HOSTS)

    def _open_data_folder(self) -> None:
        self._settings.ensure_dirs()
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._settings.data_dir)))

    def _request(self, action: str) -> None:
        self.requested = action
        self.reject()

    def _request_clear(self) -> None:
        reply = QMessageBox.question(
            self,
            t("settings.clear_all"),
            t("settings.clear_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._request("clear")
