"""Search the library or browse one topic."""

from __future__ import annotations

import re
from functools import partial

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from kessel import theme
from kessel.buckets import topic_title
from kessel.evidence import display_source_name
from kessel.i18n import t, tn
from kessel.models import SearchResult
from kessel.pages.base import Card, CardList, Host, Page, button, empty_state, label
from kessel.widgets import source_location

_PREVIEW_CHARS = 220


class SearchPage(Page):
    """Find sections by meaning and words."""

    def __init__(self, host: Host) -> None:
        super().__init__(host)
        self._request = 0
        layout = self.page_layout()
        row = QHBoxLayout()
        row.setSpacing(10)
        self.input = QLineEdit()
        self.input.setPlaceholderText(t("search.placeholder"))
        self.input.setClearButtonEnabled(True)
        self.input.returnPressed.connect(self.search)
        row.addWidget(self.input, 1)
        self.topic = QComboBox()
        self.topic.setFixedWidth(220)
        self.topic.addItem(t("search.filter_topics"), "")
        self.topic.currentIndexChanged.connect(self.search)
        row.addWidget(self.topic)
        row.addWidget(button(t("search.button"), self.search))
        layout.addLayout(row)

        self.count = label("", "hintLabel")
        layout.addWidget(self.count)
        self.results = CardList()
        layout.addWidget(self.results, 1)
        self._start = empty_state(t("search.empty_title"), t("search.empty_sub"))
        layout.addWidget(self._start, 1)
        self.nothing = empty_state(t("search.no_results"), t("search.no_results_sub"))
        layout.addWidget(self.nothing, 1)
        self._show(self._start)

    def activate(self) -> None:
        """Start typing right away."""
        self.input.setFocus()

    def refresh(self) -> None:
        """Offer the current topics as a filter."""
        self.host.run("topics", self._set_topics)

    def _set_topics(self, topics: dict[str, int]) -> None:
        with QSignalBlocker(self.topic):
            current = self.topic.currentData()
            self.topic.clear()
            self.topic.addItem(t("search.filter_topics"), "")
            for name in sorted(topics, key=lambda name: topic_title(name).casefold()):
                self.topic.addItem(topic_title(name), name)
            self.topic.setCurrentIndex(max(0, self.topic.findData(current)))

    def show_topic(self, name: str) -> None:
        """List everything stored under a topic."""
        with QSignalBlocker(self.topic):
            if self.topic.findData(name) < 0:
                self.topic.addItem(topic_title(name), name)
            self.topic.setCurrentIndex(self.topic.findData(name))
        self.input.clear()
        self.search()

    def _show(self, visible: QWidget) -> None:
        for widget in (self.results, self._start, self.nothing):
            widget.setVisible(widget is visible)
        self.count.setVisible(visible is self.results)

    def search(self, *_: object) -> None:
        """Look for the text in the input, within the chosen topic."""
        query = self.input.text().strip()
        bucket = self.topic.currentData() or None
        # A slow earlier search must not replace the results of a later one.
        self._request += 1
        if not query and not bucket:
            self._show(self._start)
            return
        self.host.run(
            "search", partial(self._on_results, self._request), query=query, bucket=bucket
        )

    def _on_results(self, request: int, results: list[SearchResult]) -> None:
        if request != self._request:
            return
        if not results:
            self._show(self.nothing)
            return
        self.results.set_items([partial(self._card, result) for result in results])
        self.count.setText(tn("search.results_count", len(results)))
        self._show(self.results)

    def _card(self, result: SearchResult) -> QFrame:
        chunk = result.chunk
        # Markdown headings lose their markers, because the preview is a single paragraph.
        preview_text = " ".join(re.sub(r"(?m)^#+\s+", "", chunk.content).split())
        is_long = len(preview_text) > _PREVIEW_CHARS
        shortened = f"{preview_text[:_PREVIEW_CHARS]}…" if is_long else preview_text
        name = display_source_name(chunk.source)

        card = Card("resultCard")
        card.setAccessibleName(f"{name}: {shortened}")
        card.clicked.connect(partial(self.host.open_document, chunk.source, chunk.id))
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        source = label(name, "resultSource")
        source.setToolTip(source_location(chunk.source))
        top.addWidget(source)
        if chunk.bucket:
            top.addWidget(label(topic_title(chunk.bucket), "topicBadge"))
        top.addStretch()
        if result.score:
            top.addWidget(self._relevance(result.score))
        layout.addLayout(top)

        preview = label(shortened, "resultPreview", wrap=True)
        layout.addWidget(preview)
        if is_long:
            toggle = QPushButton(t("expand.more"))
            toggle.setObjectName("expandToggle")
            toggle.setCursor(Qt.CursorShape.PointingHandCursor)
            toggle.setCheckable(True)

            def expand(expanded: bool) -> None:
                preview.setText(chunk.content if expanded else shortened)
                toggle.setText(t("expand.less" if expanded else "expand.more"))

            toggle.toggled.connect(expand)
            layout.addWidget(toggle, alignment=Qt.AlignmentFlag.AlignLeft)
        return card

    @staticmethod
    def _relevance(score: float) -> QWidget:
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
        number = label(f"{percent} %", "topicCount")
        theme.set_tabular_nums(number)
        layout.addWidget(number)
        return widget
