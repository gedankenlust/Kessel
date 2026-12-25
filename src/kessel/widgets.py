"""Small UI building blocks shared by the desktop windows."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QWidget,
)

from kessel import theme
from kessel.i18n import t
from kessel.web import is_url

PACKAGE_DIR = (
    Path(sys._MEIPASS) / "kessel"  # type: ignore[attr-defined]
    if getattr(sys, "frozen", False)
    else Path(__file__).resolve().parent
)
_ICON_DIR = PACKAGE_DIR / "icons"


def prefers_reduced_motion() -> bool:
    """Honor accessibility requests to minimize animation."""
    return os.environ.get("KESSEL_REDUCED_MOTION", "").lower() in ("1", "true", "yes")


def app_icon_path() -> Path:
    """Return the app icon from the installed package or the source checkout."""
    installed = PACKAGE_DIR / "app_icons"
    folder = installed if installed.is_dir() else PACKAGE_DIR.parents[1] / "assets" / "app_icons"
    return folder / "macos-default.png"


def _recolor_svg(name: str, color: str) -> bytes:
    data = (_ICON_DIR / f"{name}.svg").read_bytes()
    return data.replace(b"currentColor", color.encode("utf-8"))


def svg_icon(name: str, size: int, color: str) -> QSvgWidget:
    """Load a bundled SVG icon in the given color."""
    svg = QSvgWidget()
    svg.load(_recolor_svg(name, color))
    svg.setFixedSize(size, size)
    return svg


def button_icon(name: str, normal: str, active: str, size: int = 20) -> QIcon:
    """Create an icon that switches color while its control is active."""
    icon = QIcon()
    states = (
        (normal, QIcon.Mode.Normal, QIcon.State.Off),
        (active, QIcon.Mode.Normal, QIcon.State.On),
        (active, QIcon.Mode.Selected, QIcon.State.Off),
        (active, QIcon.Mode.Active, QIcon.State.Off),
    )
    for color, mode, state in states:
        renderer = QSvgRenderer(_recolor_svg(name, color))
        pixmap = QPixmap(size * 2, size * 2)
        pixmap.setDevicePixelRatio(2)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        icon.addPixmap(pixmap, mode, state)
    return icon


def set_button_text(button: QPushButton, text: str) -> None:
    """Label a primary or secondary button: uppercase and tracked (DESIGN.md, section 5)."""
    button.setText(text.upper())
    theme.set_tracking(button, theme.TRACK_LABEL)


def short_path(path: str) -> str:
    """Write a path inside the home folder with a tilde."""
    absolute, home = Path(path).expanduser(), Path.home()
    return f"~/{absolute.relative_to(home)}" if absolute.is_relative_to(home) else str(absolute)


def source_location(source: str) -> str:
    """Describe where a source lives, or nothing for notes typed into Kessel."""
    if is_url(source):
        return source
    return short_path(source) if Path(source).is_absolute() else ""


def has_original(source: str) -> bool:
    """Return whether there is a page or a file to open."""
    return is_url(source) or (Path(source).is_absolute() and Path(source).exists())


def open_original(source: str) -> None:
    """Open the page or the file a document was read from."""
    QDesktopServices.openUrl(QUrl(source) if is_url(source) else QUrl.fromLocalFile(source))


class Toast(QFrame):
    """Short auto-dismissing status message."""

    def __init__(
        self, parent: QWidget, message: str, kind: str = "info", duration_ms: int = 3000
    ) -> None:
        super().__init__(parent)
        suffix = "" if kind == "info" else kind.capitalize()
        self.setObjectName(f"toast{suffix}")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 12, 12, 12)
        layout.setSpacing(12)

        self.label = QLabel(message)
        self.label.setObjectName(f"toastText{suffix}")
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setMinimumWidth(min(320, self.label.sizeHint().width()))
        layout.addWidget(self.label, 1)

        close_btn = QPushButton("×")
        close_btn.setObjectName("toastClose")
        close_btn.setFixedSize(24, 24)
        close_btn.setToolTip(t("toast.close"))
        close_btn.setAccessibleName(t("toast.close"))
        close_btn.clicked.connect(self.deleteLater)
        layout.addWidget(close_btn, alignment=Qt.AlignmentFlag.AlignTop)

        self.setMaximumWidth(400)
        self.adjustSize()
        # Owned by the toast, so closing it early also cancels the timer.
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._fade_out)
        self._timer.start(duration_ms)

    def _fade_out(self) -> None:
        if prefers_reduced_motion():
            self.deleteLater()
            return
        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        self._animation: Any = QPropertyAnimation(effect, b"opacity", self)
        self._animation.setDuration(400)
        self._animation.setStartValue(1.0)
        self._animation.setEndValue(0.0)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.finished.connect(self.deleteLater)
        self._animation.start()
