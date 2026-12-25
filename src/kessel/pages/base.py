"""What all pages share: their view of the window and a few building blocks."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Protocol

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from kessel.i18n import t
from kessel.widgets import prefers_reduced_motion, set_button_text
from kessel.worker import Worker

_BATCH = 40
_FILTER_DELAY_MS = 150


class Host(Protocol):
    """The parts of the main window that pages use."""

    @property
    def colors(self) -> dict[str, str]:
        """The colors of the current theme."""

    def run(
        self,
        task: str,
        on_success: Callable[[Any], object],
        on_failure: Callable[[str], object] | None = None,
        on_progress: Callable[[str], object] | None = None,
        **kwargs: Any,
    ) -> Worker:
        """Run a task off the UI thread and hand its outcome back."""

    def run_import(
        self,
        task: str,
        on_success: Callable[[Any], object],
        on_failure: Callable[[str], object] | None = None,
        **kwargs: Any,
    ) -> None:
        """Run a task that adds content; the user can cancel it in the header."""

    def import_paths(self, paths: list[Any]) -> None:
        """Import files and folders."""

    def import_url(self, url: str) -> None:
        """Import a web page."""

    def show_toast(self, message: str, kind: str = "info", duration_ms: int = 3500) -> None:
        """Show a short message."""

    def set_activity(self, text: str) -> None:
        """Show what Kessel is doing in the background."""

    def confirm(self, title: str, question: str) -> bool:
        """Ask before something is lost."""

    def select_page(self, page: str) -> None:
        """Switch to a page."""

    def refresh(self) -> None:
        """Reload what the visible page shows."""

    def open_topic(self, name: str) -> None:
        """Browse everything stored under a topic."""

    def open_document(self, source: str, chunk_id: str = "") -> None:
        """Show the stored text of a document, starting at a section."""

    def watch_folder(self, folder: str) -> None:
        """Start to keep a folder in step."""

    def unwatch_folder(self, folder: str) -> None:
        """Stop to keep a folder in step."""


class Page(QWidget):
    """A page of the main window."""

    def __init__(self, host: Host) -> None:
        super().__init__()
        self.host = host

    def refresh(self) -> None:
        """Reload the content when the page is shown or the library changed."""

    def activate(self) -> None:
        """Put the cursor where the user will most likely type."""

    def apply_theme(self) -> None:
        """Redraw what a style sheet cannot reach."""

    def page_layout(self) -> QVBoxLayout:
        """Create the layout with the margins all pages use."""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        return layout


def clear_layout(layout: QLayout) -> None:
    """Delete everything in a layout."""
    while (item := layout.takeAt(0)) is not None:
        widget, child = item.widget(), item.layout()
        if widget is not None:
            widget.hide()
            widget.deleteLater()
        elif child is not None:
            clear_layout(child)


def label(text: str, name: str, wrap: bool = False) -> QLabel:
    """Create a plain text label; the name selects its style."""
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(wrap)
    return widget


def button(
    text: str, on_click: Callable[[], object], name: str = "", icon: QIcon | None = None
) -> QPushButton:
    """Create a button; the name selects its style."""
    widget = QPushButton()
    set_button_text(widget, text)
    if name:
        widget.setObjectName(name)
    if icon is not None:
        widget.setIcon(icon)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    widget.clicked.connect(lambda: on_click())
    return widget


def spinner() -> QFrame:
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


def empty_state(title: str, subtitle: str, on_add: Callable[[], object] | None = None) -> QWidget:
    """Explain an empty page and offer the way out."""
    widget = QWidget()
    layout = QVBoxLayout(widget)
    layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
    layout.setSpacing(10)
    layout.addWidget(spinner(), alignment=Qt.AlignmentFlag.AlignCenter)
    for text, name in ((title, "emptyTitle"), (subtitle, "emptySubtitle")):
        layout.addWidget(label(text, name), alignment=Qt.AlignmentFlag.AlignCenter)
    if on_add is not None:
        layout.addSpacing(6)
        layout.addWidget(
            button(t("topics.add_content"), on_add), alignment=Qt.AlignmentFlag.AlignCenter
        )
    return widget


def filter_timer(parent: QWidget, on_timeout: Callable[[], object]) -> QTimer:
    """Wait for a short pause in typing before a list is filtered."""
    timer = QTimer(parent)
    timer.setSingleShot(True)
    timer.setInterval(_FILTER_DELAY_MS)
    timer.timeout.connect(on_timeout)
    return timer


class Card(QFrame):
    """A card that works like a button, with the mouse and the keyboard."""

    clicked = Signal()

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setObjectName(name)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Claim the click, so that the release arrives here, too."""
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """React to a left click that also ends on the card."""
        inside = self.rect().contains(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and inside:
            self.clicked.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """React to Return and Space."""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)


class CardList(QScrollArea):
    """A scrolling list that creates its cards only when they are about to be seen.

    A library can hold thousands of documents, and creating a card takes far longer than
    drawing it.
    """

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        container = QWidget()
        self._layout = QVBoxLayout(container)
        self._layout.setContentsMargins(0, 0, 4, 0)
        self._layout.setSpacing(10)
        self._layout.addStretch()
        self.setWidget(container)
        self._builders: Sequence[Callable[[], QWidget]] = ()
        self._built = 0
        self.verticalScrollBar().valueChanged.connect(self._fill)

    def set_items(
        self, builders: Sequence[Callable[[], QWidget]], keep_place: bool = False
    ) -> None:
        """Show new cards, at the top or where the user was reading."""
        place, built = self.verticalScrollBar().value(), self._built
        while self._layout.count() > 1:
            item = self._layout.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._builders, self._built = builders, 0
        self._build(max(_BATCH, built if keep_place else 0))
        if keep_place:
            self._layout.activate()
            QTimer.singleShot(0, self, lambda: self.verticalScrollBar().setValue(place))
        else:
            self.verticalScrollBar().setValue(0)

    def cards(self) -> list[QWidget]:
        """Return the cards created so far."""
        items = (self._layout.itemAt(i) for i in range(self._layout.count() - 1))
        widgets = (item.widget() for item in items if item is not None)
        return [widget for widget in widgets if widget is not None]

    def _build(self, count: int) -> None:
        for builder in self._builders[self._built : self._built + count]:
            self._layout.insertWidget(self._layout.count() - 1, builder())
        self._built = min(len(self._builders), self._built + count)

    def _fill(self, *_: object) -> None:
        bar = self.verticalScrollBar()
        if self._built < len(self._builders) and bar.maximum() - bar.value() < 2 * self.height():
            self._build(_BATCH)

    def resizeEvent(self, event: Any) -> None:
        """Fill a window that became taller."""
        super().resizeEvent(event)
        self._fill()

    def event(self, event: QEvent) -> bool:
        """Fill the list once its size is known."""
        handled = super().event(event)
        if event.type() == QEvent.Type.LayoutRequest:
            self._fill()
        return handled
