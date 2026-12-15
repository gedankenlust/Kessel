"""Global quick-capture dialog (Cmd/Ctrl+K) for Kessel."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from kessel.i18n import t
from kessel.ingest import is_url


class OmniboxDialog(QDialog):
    """One input for everything: a URL is imported, a question asked, anything else searched."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(t("omnibox.title"))
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 24)
        layout.setSpacing(0)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(20, 20, 20, 20)
        card_layout.setSpacing(12)

        hint = QLabel(t("omnibox.hint"))
        hint.setObjectName("hintLabel")
        hint.setWordWrap(True)
        card_layout.addWidget(hint)

        self._input = QLineEdit()
        self._input.setPlaceholderText(t("omnibox.placeholder"))
        self._input.setMinimumHeight(44)
        self._input.returnPressed.connect(self._submit)
        card_layout.addWidget(self._input)

        layout.addWidget(card)
        layout.addStretch()

        self._action: tuple[str, str] | None = None

    def _submit(self) -> None:
        text = self._input.text().strip()
        if not text:
            self.reject()
            return

        lowered = text.lower()
        chat_prefixes = ("frage:", "question:", "q:")
        if is_url(text):
            self._action = ("ingest_url", text)
        elif text.endswith("?") or any(lowered.startswith(p) for p in chat_prefixes):
            # Strip optional chat prefix so the question stays clean.
            for prefix in chat_prefixes:
                if lowered.startswith(prefix):
                    text = text[len(prefix) :].strip()
                    break
            self._action = ("chat", text)
        else:
            self._action = ("search", text)
        self.accept()

    def action(self) -> tuple[str, str] | None:
        """Return the chosen action and payload after the dialog is accepted."""
        return self._action
