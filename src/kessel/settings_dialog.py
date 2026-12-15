"""Settings dialog of the desktop app."""

from __future__ import annotations

from urllib.parse import urlparse

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from kessel.config import get_settings, reset_settings, save_config
from kessel.i18n import set_language, t
from kessel.widgets import set_button_text

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class SettingsDialog(QDialog):
    """Edit models, chunking and language, or delete all data."""

    def __init__(self, parent: QWidget | None = None, models: list[str] | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("settings.title"))
        self.setMinimumWidth(520)
        self._settings = get_settings()
        self._models = models or []
        self.clear_requested = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(16)
        layout.addWidget(self._build_form())
        layout.addWidget(self._build_danger_zone())
        layout.addLayout(self._build_buttons())

    def _build_form(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        form = QVBoxLayout(card)
        form.setContentsMargins(20, 16, 20, 20)
        form.setSpacing(6)

        self._ollama_url = QLineEdit(self._settings.ollama_url)
        self._ollama_url.textChanged.connect(self._update_ollama_warning)
        self._add_field(form, "settings.ollama_url", self._ollama_url)
        self._ollama_warning = QLabel(t("settings.remote_ollama_warning"))
        self._ollama_warning.setObjectName("errorLabel")
        self._ollama_warning.setWordWrap(True)
        form.addWidget(self._ollama_warning)
        self._update_ollama_warning(self._ollama_url.text())

        self._chat_model = self._model_input(self._settings.chat_model)
        self._add_field(form, "settings.chat_model", self._chat_model)
        self._embedding_model = self._model_input(self._settings.embedding_model)
        self._add_field(form, "settings.embedding_model", self._embedding_model)
        self._vision_model = self._model_input(self._settings.vision_model)
        self._add_field(form, "settings.vision_model", self._vision_model)

        row = QHBoxLayout()
        row.setSpacing(16)
        self._chunk_size = QSpinBox()
        self._chunk_size.setRange(128, 4000)
        self._chunk_size.setSingleStep(100)
        self._chunk_size.setValue(self._settings.chunk_size)
        self._chunk_size.setToolTip(t("settings.chunk_size_hint"))
        self._language = QComboBox()
        self._language.addItem("English", "en")
        self._language.addItem("Deutsch", "de")
        self._language.setCurrentIndex(max(0, self._language.findData(self._settings.language)))
        for key, widget in (
            ("settings.chunk_size", self._chunk_size),
            ("settings.language", self._language),
        ):
            column = QVBoxLayout()
            column.setSpacing(6)
            self._add_field(column, key, widget)
            row.addLayout(column, 1)
        form.addLayout(row)

        form.addSpacing(10)
        data_row = QHBoxLayout()
        data_row.setSpacing(12)
        data_path = QLabel(f"{t('settings.data_folder')}: {self._settings.data_dir}")
        data_path.setObjectName("hintLabel")
        data_path.setWordWrap(True)
        data_row.addWidget(data_path, 1)
        open_btn = QPushButton()
        set_button_text(open_btn, t("settings.open_data_folder"))
        open_btn.setObjectName("secondary")
        open_btn.setAutoDefault(False)
        open_btn.clicked.connect(self._open_data_folder)
        data_row.addWidget(open_btn)
        form.addLayout(data_row)
        return card

    @staticmethod
    def _add_field(layout: QVBoxLayout, label_key: str, widget: QWidget) -> None:
        label = QLabel(t(label_key))
        label.setObjectName("fieldLabel")
        label.setBuddy(widget)
        layout.addSpacing(4)
        layout.addWidget(label)
        layout.addWidget(widget)

    def _model_input(self, current: str) -> QComboBox:
        box = QComboBox()
        box.setEditable(True)
        box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        box.addItems(self._models)
        box.setCurrentText(current)
        return box

    def _build_danger_zone(self) -> QFrame:
        danger = QFrame()
        danger.setObjectName("dangerCard")
        layout = QHBoxLayout(danger)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(16)
        hint = QLabel(t("settings.clear_hint"))
        hint.setObjectName("fieldLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint, 1)
        clear_btn = QPushButton()
        set_button_text(clear_btn, t("settings.clear_all"))
        clear_btn.setObjectName("dangerButton")
        clear_btn.setAutoDefault(False)
        clear_btn.clicked.connect(self._request_clear)
        layout.addWidget(clear_btn)
        return danger

    def _build_buttons(self) -> QHBoxLayout:
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch()
        cancel_btn = QPushButton()
        set_button_text(cancel_btn, t("settings.cancel"))
        cancel_btn.setObjectName("secondary")
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        buttons.addWidget(cancel_btn)
        save_btn = QPushButton()
        set_button_text(save_btn, t("settings.save"))
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._save)
        buttons.addWidget(save_btn)
        return buttons

    def _save(self) -> None:
        changed = self._settings.model_copy(
            update={
                "ollama_url": self._ollama_url.text().strip() or self._settings.ollama_url,
                "chat_model": self._chat_model.currentText().strip() or self._settings.chat_model,
                "embedding_model": self._embedding_model.currentText().strip()
                or self._settings.embedding_model,
                "vision_model": self._vision_model.currentText().strip()
                or self._settings.vision_model,
                "chunk_size": self._chunk_size.value(),
                "language": self._language.currentData(),
            }
        )
        try:
            save_config(changed)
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

    def _request_clear(self) -> None:
        reply = QMessageBox.question(
            self,
            t("settings.clear_all"),
            t("settings.clear_confirm"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.clear_requested = True
            self.reject()
