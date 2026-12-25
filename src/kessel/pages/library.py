"""Manage everything that is stored."""

from __future__ import annotations

from functools import partial

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from kessel.buckets import topic_title
from kessel.dialogs import ask_text
from kessel.evidence import display_source_name
from kessel.i18n import t, tn
from kessel.models import SourceInfo
from kessel.pages.base import Card, CardList, Host, Page, empty_state, filter_timer, label
from kessel.widgets import button_icon, has_original, open_original, source_location


class LibraryPage(Page):
    """All documents, with what can be done to them."""

    def __init__(self, host: Host) -> None:
        super().__init__(host)
        self.sources: list[SourceInfo] = []
        layout = self.page_layout()
        self._toolbar = QWidget()
        row = QHBoxLayout(self._toolbar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(t("library.placeholder"))
        self.filter.setClearButtonEnabled(True)
        self._timer = filter_timer(self, self.show_cards)
        self.filter.textChanged.connect(self._timer.start)
        row.addWidget(self.filter, 1)
        self.order = QComboBox()
        self.order.setFixedWidth(220)
        self.order.setAccessibleName(t("library.order"))
        for name in ("name", "newest", "topic"):
            self.order.addItem(t(f"library.order_{name}"), name)
        self.order.currentIndexChanged.connect(lambda _: self.show_cards())
        row.addWidget(self.order)
        layout.addWidget(self._toolbar)
        self.list = CardList()
        layout.addWidget(self.list, 1)
        self.empty = empty_state(
            t("library.empty_title"), t("library.empty_sub"), partial(host.select_page, "add")
        )
        layout.addWidget(self.empty, 1)
        self._set_sources([])

    def refresh(self) -> None:
        """Load the documents."""
        self.host.run("library", self._set_sources)

    def activate(self) -> None:
        """Start filtering right away."""
        self.filter.setFocus()

    def _set_sources(self, sources: list[SourceInfo]) -> None:
        self.sources = sorted(sources, key=lambda info: display_source_name(info.source).casefold())
        for widget in (self._toolbar, self.list):
            widget.setVisible(bool(sources))
        self.empty.setVisible(not sources)
        self.show_cards(keep_place=True)

    def _ordered(self) -> list[SourceInfo]:
        order = self.order.currentData()
        if order == "newest":
            return sorted(self.sources, key=lambda info: info.created_at, reverse=True)
        if order == "topic":
            return sorted(self.sources, key=lambda info: topic_title(info.bucket).casefold())
        return self.sources

    def show_cards(self, keep_place: bool = False) -> None:
        """Show the documents that match the filter, in the chosen order."""
        needle = self.filter.text().strip().casefold()
        self.list.set_items(
            [
                partial(self._card, info)
                for info in self._ordered()
                if needle in info.source.casefold() or needle in topic_title(info.bucket).casefold()
            ],
            keep_place,
        )

    def _card(self, info: SourceInfo) -> QFrame:
        name, location = display_source_name(info.source), source_location(info.source)
        card = Card("libraryCard")
        card.setAccessibleName(name)
        card.clicked.connect(partial(self.host.open_document, info.source))
        layout = QHBoxLayout(card)
        layout.setContentsMargins(18, 12, 12, 12)
        layout.setSpacing(8)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(name, "resultSource", wrap=True))
        parts = (topic_title(info.bucket), tn("library.chunks", info.chunks), location)
        details = label(" · ".join(filter(None, parts)), "topicCount")
        details.setToolTip(location)
        # Long paths are cut off at the edge instead of widening the window.
        details.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        texts.addWidget(details)
        layout.addLayout(texts, 1)

        more = QPushButton()
        more.setObjectName("ghost")
        colors = self.host.colors
        more.setIcon(button_icon("more", colors["textMuted"], colors["accent"]))
        more.setIconSize(QSize(20, 20))
        more.setFixedSize(44, 44)
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setToolTip(t("library.more"))
        more.setAccessibleName(f"{t('library.more')}: {name}")
        more.clicked.connect(partial(self._show_menu, info, more))
        layout.addWidget(more)
        return card

    def menu(self, info: SourceInfo) -> QMenu:
        """Return what can be done to a document."""
        menu = QMenu(self)
        menu.addAction(t("library.open"), partial(self.host.open_document, info.source))
        if has_original(info.source):
            menu.addAction(t("library.open_original"), partial(open_original, info.source))
            menu.addAction(t("library.reingest"), partial(self.reingest, info.source))
        menu.addAction(t("library.move"), partial(self._on_move, info))
        menu.addSeparator()
        menu.addAction(t("library.delete"), partial(self.delete, info.source))
        return menu

    def _show_menu(self, info: SourceInfo, anchor: QPushButton, *_: object) -> None:
        menu = self.menu(info)
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        menu.deleteLater()

    def reingest(self, source: str) -> None:
        """Read the original again."""
        self.host.run_import("reingest", self._on_reingested, source=source)

    def _on_reingested(self, count: int) -> None:
        message = tn("toast.saved", count) if count else t("toast.unchanged")
        self.host.show_toast(message, kind="success" if count else "info")
        self.host.refresh()

    def _on_move(self, info: SourceInfo) -> None:
        topics = sorted({topic_title(other.bucket) for other in self.sources}, key=str.casefold)
        topic = ask_text(
            self, t("library.move"), t("library.move_hint"), topic_title(info.bucket), topics
        )
        if topic and topic != topic_title(info.bucket):
            self.host.run("move", lambda _: self.host.refresh(), source=info.source, topic=topic)

    def delete(self, source: str) -> None:
        """Remove a document from Kessel after a question."""
        question = t("library.delete_confirm", source=display_source_name(source))
        if self.host.confirm(t("library.delete"), question):
            self.host.run("delete", lambda _: self.host.refresh(), source=source)
