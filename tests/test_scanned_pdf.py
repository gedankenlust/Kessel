"""Tests for reading scanned PDFs."""

import sys
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QFont, QImage, QPageSize, QPainter, QPdfWriter
from PySide6.QtWidgets import QApplication

from kessel import vision, worker
from kessel.ingest import extract_text, ingest_file
from tests.conftest import FakeEmbedder

_PAGE = QRect(0, 0, 1654, 2339)  # A4 at 200 dpi.
_LONG_TEXT = "This page has a text layer with more than fifty characters in it."


@pytest.fixture(autouse=True)
def qt_app() -> QApplication:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    return app


def _scan(text: str) -> QImage:
    image = QImage(_PAGE.size(), QImage.Format.Format_Grayscale8)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    font = QFont()
    font.setPixelSize(40)
    painter.setFont(font)
    painter.drawText(_PAGE.adjusted(150, 150, -150, -150), Qt.TextFlag.TextWordWrap, text)
    painter.end()
    return image


def _write_pdf(path: Path, *pages: tuple[QImage | None, str]) -> Path:
    """Write one page per (scanned image, text layer)."""
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setResolution(200)
    painter = QPainter(writer)
    for number, (image, text) in enumerate(pages):
        if number:
            writer.newPage()
        if image is not None:
            painter.drawImage(painter.viewport(), image)
        if text:
            painter.drawText(QPoint(100, 100), text)
    painter.end()
    return path


@pytest.fixture
def fake_reader(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vision, "read_scanned_page", lambda page: "Read from the scan")


@pytest.mark.usefixtures("fake_reader")
def test_only_scanned_pages_are_read_as_images(tmp_path: Path) -> None:
    scan = _scan("x")
    path = _write_pdf(
        tmp_path / "mixed.pdf",
        (None, _LONG_TEXT),
        (scan, ""),
        (scan, "Made with ScanApp"),
        (scan, _LONG_TEXT),
        (None, "Chapter 2"),
        (None, ""),
    )
    pages: list[tuple[int, int]] = []
    text = extract_text(path, lambda page, total: pages.append((page, total)))
    assert pages == [(2, 6), (3, 6)]
    assert [part for part in text.split("\n\n") if part] == [
        _LONG_TEXT,
        "Read from the scan",
        "Read from the scan",
        _LONG_TEXT,
        "Chapter 2",
    ]


@pytest.mark.usefixtures("fake_reader")
def test_the_app_shows_which_page_it_reads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(worker, "EmbeddingClient", FakeEmbedder)
    path = _write_pdf(tmp_path / "scan.pdf", (_scan("x"), ""), (_scan("x"), ""))
    task = worker.Worker("ingest", paths=[path])
    messages: list[str] = []
    task.progress.connect(messages.append)
    task.run()
    assert messages[1:] == ["Reading page 1 of 2: scan.pdf", "Reading page 2 of 2: scan.pdf"]


def test_pdf_without_any_text_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(vision, "read_scanned_page", lambda page: "")
    with pytest.raises(ValueError, match="No text"):
        ingest_file(_write_pdf(tmp_path / "blank.pdf", (_scan(""), "")))


def test_other_systems_use_the_vision_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []

    def fake_ask(model: str, messages: list[dict[str, object]], **options: object) -> str:
        calls.append({"model": model, **messages[0], **options})
        return "Deposit: 2400 Euro"

    monkeypatch.setattr(vision, "_USE_MACOS", False)
    monkeypatch.setattr(vision, "ask", fake_ask)
    path = _write_pdf(tmp_path / "scan.pdf", (_scan("x"), ""))
    assert extract_text(path) == "Deposit: 2400 Euro"
    (image,) = calls[0]["images"]  # type: ignore[misc]
    size = QImage.fromData(image).size()
    assert max(size.width(), size.height()) == 2000
    assert calls[0]["max_tokens"]


def test_a_failing_page_fails_the_import(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Nothing listens at the Ollama address in tests.
    monkeypatch.setattr(vision, "_USE_MACOS", False)
    path = _write_pdf(tmp_path / "scan.pdf", (None, _LONG_TEXT), (_scan("x"), ""))
    with pytest.raises(RuntimeError, match="Could not read the image"):
        ingest_file(path)


def test_unreadable_pages_are_read_again_in_strips(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    heights: list[int] = []

    def recognize(pixels: np.ndarray) -> list[str]:
        heights.append(pixels.shape[0])
        return [f"strip {len(heights) - 1}"] if len(heights) > 1 else []

    monkeypatch.setattr(vision, "_USE_MACOS", True)
    monkeypatch.setattr(vision, "_recognize", recognize)
    path = _write_pdf(tmp_path / "dense.pdf", (_scan("word " * 1000), ""))
    assert extract_text(path).splitlines() == [f"strip {n}" for n in range(1, len(heights))]
    assert len(heights) > 3


def test_margins_are_cut_off_but_not_faint_text() -> None:
    pixels = np.full((2339, 1654), 250, dtype=np.uint8)
    pixels[300:330, 200:900] = 20
    pixels[600:630, 200:1200] = 190
    trimmed = vision._trim(pixels)
    assert trimmed.shape[0] < 600 and trimmed.shape[1] < 1300
    assert (trimmed == 20).sum() == 30 * 700
    assert (trimmed == 190).sum() == 30 * 1000
    blank = np.full((2339, 1654), 250, dtype=np.uint8)
    assert vision._trim(blank).shape == blank.shape


@pytest.mark.skipif(sys.platform != "darwin", reason="uses the text recognition of macOS")
def test_macos_reads_a_scan(tmp_path: Path) -> None:
    scan = _scan("Die Kaution beträgt 2400 Euro und wird nach dem Auszug zurückgezahlt.")
    path = _write_pdf(tmp_path / "scan.pdf", (scan, ""), (_scan(""), ""))
    (chunk,) = ingest_file(path)
    assert "Kaution beträgt 2400 Euro" in " ".join(chunk.content.split())
