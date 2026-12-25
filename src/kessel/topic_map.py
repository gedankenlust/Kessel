"""Interactive map that places related topics close together."""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from kessel import theme
from kessel.buckets import TopicPoint, topic_title
from kessel.i18n import tn

_MIN_RADIUS = 34.0
_MAX_RADIUS = 78.0
_GAP = 14.0
_MARGIN = 12.0
_RELAX_STEPS = 400


def mix(cold: str, hot: str, heat: float) -> QColor:
    """Blend two colors; 0 is cold and 1 is hot."""
    start, end = QColor(cold), QColor(hot)
    return QColor(
        round(start.red() + (end.red() - start.red()) * heat),
        round(start.green() + (end.green() - start.green()) * heat),
        round(start.blue() + (end.blue() - start.blue()) * heat),
    )


def heat_of(points: list[TopicPoint]) -> list[float]:
    """Rate how much each topic holds, from 0 for the smallest to 1 for the largest."""
    counts = [point.count for point in points]
    low, high = min(counts, default=0), max(counts, default=0)
    return [math.sqrt((count - low) / (high - low)) if high > low else 0.0 for count in counts]


def arrange(points: list[TopicPoint], width: float, height: float) -> list[tuple[QPointF, float]]:
    """Scale the topics to the available area and push overlapping ones apart."""
    if not points:
        return []
    largest = max(point.count for point in points)
    radii = [
        _MIN_RADIUS + (_MAX_RADIUS - _MIN_RADIUS) * math.sqrt(point.count / largest)
        for point in points
    ]
    # Shrink everything if the circles would cover too much of the canvas to fit.
    covered = sum(math.pi * (radius + _GAP / 2) ** 2 for radius in radii)
    scale = min(1.0, math.sqrt(0.5 * width * height / covered)) if covered else 1.0
    radii = [radius * scale for radius in radii]

    def clamp(value: float, radius: float, size: float) -> float:
        low, high = radius + _MARGIN, size - radius - _MARGIN
        return size / 2 if low > high else min(high, max(low, value))

    xs = [clamp(point.x * width, r, width) for point, r in zip(points, radii, strict=True)]
    ys = [clamp(point.y * height, r, height) for point, r in zip(points, radii, strict=True)]
    for _ in range(_RELAX_STEPS):
        moved = False
        for i in range(len(points)):
            for j in range(i + 1, len(points)):
                dx, dy = xs[j] - xs[i], ys[j] - ys[i]
                distance = math.hypot(dx, dy)
                overlap = radii[i] + radii[j] + _GAP * scale - distance
                if overlap <= 0.5:
                    continue
                if distance < 1e-6:
                    angle = 2.4 * (i + j)  # Any fixed direction separates identical positions.
                    dx, dy, distance = math.cos(angle), math.sin(angle), 1.0
                push_x, push_y = dx / distance * overlap / 2, dy / distance * overlap / 2
                xs[i], ys[i] = xs[i] - push_x, ys[i] - push_y
                xs[j], ys[j] = xs[j] + push_x, ys[j] + push_y
                moved = True
        xs = [clamp(x, radius, width) for x, radius in zip(xs, radii, strict=True)]
        ys = [clamp(y, radius, height) for y, radius in zip(ys, radii, strict=True)]
        if not moved:
            break
    return [(QPointF(x, y), radius) for x, y, radius in zip(xs, ys, radii, strict=True)]


class TopicMap(QWidget):
    """Draw topics as circles sized by their amount of content."""

    topic_clicked = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._points: list[TopicPoint] = []
        self._circles: list[tuple[QPointF, float]] = []
        self._heat: list[float] = []
        self._active = -1
        self._colors = theme.LIGHT
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def set_colors(self, colors: dict[str, str]) -> None:
        """Switch the color theme."""
        self._colors = colors
        self.update()

    def set_points(self, points: list[TopicPoint]) -> None:
        """Show the given topics."""
        self._points = sorted(points, key=lambda point: -point.count)
        self._heat = heat_of(self._points)
        self._active = -1
        self.setAccessibleName(", ".join(topic_title(point.name) for point in self._points))
        self._arrange()

    def _arrange(self) -> None:
        self._circles = arrange(self._points, self.width(), self.height())
        self.update()

    def resizeEvent(self, event: Any) -> None:
        """Lay the topics out again for the new size."""
        super().resizeEvent(event)
        self._arrange()

    def paintEvent(self, event: Any) -> None:
        """Draw all topics; the more a topic holds, the more it glows."""
        colors = self._colors
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for index, (point, (center, radius)) in enumerate(
            zip(self._points, self._circles, strict=True)
        ):
            active = index == self._active
            heat = 1.0 if active else self._heat[index]
            painter.setBrush(mix(colors["surface"], colors["accentTint"], heat))
            painter.setPen(
                QPen(mix(colors["hairline"], colors["accent"], heat), 2 if active else 1)
            )
            painter.drawEllipse(center, radius, radius)
            self._draw_label(painter, point, center, radius, colors)
        painter.end()

    @staticmethod
    def _draw_label(
        painter: QPainter,
        point: TopicPoint,
        center: QPointF,
        radius: float,
        colors: dict[str, str],
    ) -> None:
        font = QFont(theme.FONT_FAMILY)
        font.setPixelSize(max(11, min(15, round(radius / 4))))
        font.setWeight(QFont.Weight.DemiBold)
        width = radius * 1.7
        words = topic_title(point.name).split()
        metrics = QFontMetricsF(font)
        while font.pixelSize() > 10 and max(map(metrics.horizontalAdvance, words)) > width:
            font.setPixelSize(font.pixelSize() - 1)
            metrics = QFontMetricsF(font)

        lines: list[str] = []
        for word in words:
            if lines and metrics.horizontalAdvance(f"{lines[-1]} {word}") <= width:
                lines[-1] = f"{lines[-1]} {word}"
            else:
                lines.append(word)
        visible = max(1, int(radius * 1.2 / metrics.height()) - 1)
        if len(lines) > visible:
            lines = [*lines[: visible - 1], f"{lines[visible - 1]}…"]
        lines = [metrics.elidedText(line, Qt.TextElideMode.ElideRight, width) for line in lines]

        top = center.y() - metrics.height() * (len(lines) + 1) / 2
        box = QRectF(center.x() - width / 2, top, width, metrics.height())
        painter.setFont(font)
        painter.setPen(QColor(colors["text"]))
        for line in lines:
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, line)
            box.translate(0, metrics.height())
        font.setFamily(theme.MONO_FAMILY)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        painter.setPen(QColor(colors["textMuted"]))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, str(point.count))

    def _topic_at(self, position: QPointF) -> int:
        for index, (center, radius) in enumerate(self._circles):
            if math.hypot(position.x() - center.x(), position.y() - center.y()) <= radius:
                return index
        return -1

    def _set_active(self, index: int) -> None:
        if index != self._active:
            self._active = index
            self.update()

    def mouseMoveEvent(self, event: Any) -> None:
        """Highlight the topic under the pointer."""
        index = self._topic_at(event.position())
        self._set_active(index)
        if index < 0:
            self.unsetCursor()
            QToolTip.hideText()
            return
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        point = self._points[index]
        QToolTip.showText(
            event.globalPosition().toPoint(),
            f"{topic_title(point.name)}: {tn('library.chunks', point.count)}",
            self,
        )

    def leaveEvent(self, event: Any) -> None:
        """Clear the highlight."""
        self._set_active(-1)

    def mouseReleaseEvent(self, event: Any) -> None:
        """Open the clicked topic."""
        index = self._topic_at(event.position())
        if index >= 0 and event.button() == Qt.MouseButton.LeftButton:
            self.topic_clicked.emit(self._points[index].name)

    def keyPressEvent(self, event: Any) -> None:
        """Move between topics with the arrow keys and open one with Return."""
        if not self._points:
            return
        key = event.key()
        if key in (Qt.Key.Key_Right, Qt.Key.Key_Down):
            self._set_active((self._active + 1) % len(self._points))
        elif key in (Qt.Key.Key_Left, Qt.Key.Key_Up):
            self._set_active((self._active - 1) % len(self._points))
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and self._active >= 0:
            self.topic_clicked.emit(self._points[self._active].name)
        else:
            super().keyPressEvent(event)
