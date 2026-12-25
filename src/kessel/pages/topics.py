"""The topics as a list and as a map."""

from __future__ import annotations

from functools import partial
from typing import Any

from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QWidget

from kessel.buckets import topic_title
from kessel.dialogs import ask_text
from kessel.i18n import t, tn
from kessel.pages.base import (
    Card,
    CardList,
    Host,
    Page,
    button,
    empty_state,
    filter_timer,
    label,
)
from kessel.topic_map import TopicMap


class TopicsPage(Page):
    """All topics, largest first."""

    def __init__(self, host: Host) -> None:
        super().__init__(host)
        self._topics: dict[str, int] = {}
        layout = self.page_layout()
        self._toolbar = QWidget()
        row = QHBoxLayout(self._toolbar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText(t("topics.placeholder"))
        self.filter.setClearButtonEnabled(True)
        self._timer = filter_timer(self, self.show_cards)
        self.filter.textChanged.connect(self._timer.start)
        row.addWidget(self.filter, 1)
        self._refine = button(t("topics.refine"), self._on_refine, "secondary")
        self._refine.setToolTip(t("topics.refine_hint"))
        row.addWidget(self._refine)
        layout.addWidget(self._toolbar)
        self.list = CardList()
        layout.addWidget(self.list, 1)
        self.empty = empty_state(
            t("topics.empty_title"), t("topics.empty_sub"), partial(host.select_page, "add")
        )
        layout.addWidget(self.empty, 1)
        self._set_topics({})

    def refresh(self) -> None:
        """Load the topics."""
        self.host.run("topics", self._set_topics)

    def activate(self) -> None:
        """Start filtering right away."""
        self.filter.setFocus()

    def _set_topics(self, topics: dict[str, int]) -> None:
        self._topics = topics
        for widget in (self._toolbar, self.list):
            widget.setVisible(bool(topics))
        self.empty.setVisible(not topics)
        self.show_cards(keep_place=True)

    def show_cards(self, keep_place: bool = False) -> None:
        """Show the topics that match the filter."""
        needle = self.filter.text().strip().casefold()
        self.list.set_items(
            [
                partial(self._card, name, count)
                for name, count in self._topics.items()
                if needle in topic_title(name).casefold()
            ],
            keep_place,
        )

    def _card(self, name: str, count: int) -> QFrame:
        card = Card("topicCard")
        card.setAccessibleName(f"{topic_title(name)}, {tn('library.chunks', count)}")
        card.clicked.connect(partial(self.host.open_topic, name))
        row = QHBoxLayout(card)
        row.setContentsMargins(18, 10, 10, 10)
        row.addWidget(label(topic_title(name), "topicName"), 1)
        row.addWidget(label(tn("library.chunks", count), "topicCount"))
        row.addWidget(button(t("topics.rename"), partial(self._on_rename, name), "ghost"))
        return card

    def _on_rename(self, name: str) -> None:
        title = topic_title(name)
        new_name = ask_text(self, t("topics.rename"), t("topics.rename_hint"), title)
        if not new_name or new_name == title:
            return
        others = {topic_title(other) for other in self._topics if other != name}
        if new_name in others and not self.host.confirm(
            t("topics.rename"), t("topics.merge_confirm", old=title, new=new_name)
        ):
            return
        self.host.run(
            "rename_topic", lambda _: self.host.refresh(), old_name=name, new_name=new_name
        )

    def _on_refine(self) -> None:
        self._refine.setEnabled(False)
        self.host.set_activity(t("topics.refining"))
        self.host.run("refine_buckets", self._on_refined, self._on_refine_failed)

    def _on_refined(self, renamed: dict[str, str]) -> None:
        self._refine.setEnabled(True)
        self.host.set_activity("")
        self.host.show_toast(tn("toast.refined", len(renamed)), kind="success")
        self.host.refresh()

    def _on_refine_failed(self, message: str) -> None:
        self._refine.setEnabled(True)
        self.host.set_activity("")
        self.host.show_toast(message, kind="error", duration_ms=8000)


class MapPage(Page):
    """Related topics sit close together."""

    def __init__(self, host: Host) -> None:
        super().__init__(host)
        layout = self.page_layout()
        self.map = TopicMap()
        self.map.set_colors(host.colors)
        self.map.topic_clicked.connect(host.open_topic)
        layout.addWidget(self.map, 1)
        self._empty = empty_state(
            t("topics.empty_title"), t("topics.empty_sub"), partial(host.select_page, "add")
        )
        layout.addWidget(self._empty, 1)
        self._set_points([])

    def refresh(self) -> None:
        """Load the map."""
        self.host.run("map", self._set_points)

    def activate(self) -> None:
        """Let the arrow keys move between topics."""
        self.map.setFocus()

    def _set_points(self, points: list[Any]) -> None:
        self.map.setVisible(bool(points))
        self._empty.setVisible(not points)
        self.map.set_points(points)

    def apply_theme(self) -> None:
        """Redraw the map."""
        self.map.set_colors(self.host.colors)
