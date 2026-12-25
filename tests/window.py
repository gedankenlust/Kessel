"""Helpers for tests that drive the real window."""

import time
from collections.abc import Callable

from PySide6.QtWidgets import QApplication

from kessel.desktop import KesselWindow


def wait(condition: Callable[[], object], seconds: float = 15) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        QApplication.processEvents()
        time.sleep(0.005)


def idle(window: KesselWindow) -> None:
    wait(lambda: not window._workers)
    QApplication.processEvents()


def add_note(window: KesselWindow, text: str) -> None:
    window.add_page.note.setPlainText(text)
    window.add_page.save_note()
    idle(window)
