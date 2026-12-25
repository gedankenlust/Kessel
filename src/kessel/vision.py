"""Read images and scanned pages on this computer."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from PySide6.QtCore import QBuffer
from PySide6.QtGui import QImage

from kessel.config import get_settings
from kessel.i18n import t
from kessel.llm import ask

if TYPE_CHECKING:
    from pypdfium2 import PdfPage

    Pixels = np.ndarray[Any, np.dtype[np.uint8]]

# macOS reads a page in under a second; a vision model needs half a minute or more.
_USE_MACOS = sys.platform == "darwin"
_POINTS_PER_INCH = 72
_MAX_PIXELS = 5000

_DPI = 200
_RETRY_DPI = 300
_STRIP_PIXELS = 900
_STRIP_OVERLAP = 60

# An area this size belongs to the content if enough of its pixels are darker than the paper.
_BLOCK = 16
_MIN_INK_PIXELS = 8
_INK_CONTRAST = 40
_MARGIN = 70

# More pixels only cost a vision model time and context.
_MAX_MODEL_PIXELS = 2000
# More than a full page of text. Stops a model that repeats itself endlessly.
_MAX_PAGE_TOKENS = 4096


class VisionError(RuntimeError):
    """Raised when the vision model is missing or fails; another try may work."""


def _ask_about_image(prompt: str, image: bytes, max_tokens: int | None = None) -> str:
    model = get_settings().vision_model
    message = {"role": "user", "content": prompt, "images": [image]}
    try:
        return ask(model, [message], max_tokens=max_tokens)
    except Exception as exc:
        raise VisionError(t("error.vision", model=model, error=exc)) from exc


def extract_text_from_image(path: Path) -> str:
    """Transcribe the text in an image and describe what it shows."""
    return _ask_about_image(t("vision.prompt"), path.read_bytes())


def _render(page: PdfPage, dpi: int, max_pixels: int = _MAX_PIXELS) -> Pixels:
    """Draw a PDF page in shades of gray."""
    scale = min(dpi / _POINTS_PER_INCH, max_pixels / max(page.get_size()))
    pixels: Pixels = page.render(scale=scale, grayscale=True).to_numpy()
    return pixels.reshape(pixels.shape[:2])


def _to_png(pixels: Pixels) -> bytes:
    height, width = pixels.shape
    image = QImage(pixels.tobytes(), width, height, width, QImage.Format.Format_Grayscale8)
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")  # type: ignore[call-overload]
    return bytes(buffer.data().data())


def _trim(pixels: Pixels) -> Pixels:
    """Cut off empty margins, because macOS often overlooks a few lines on an empty page."""
    rows, columns = pixels.shape[0] // _BLOCK, pixels.shape[1] // _BLOCK
    ink = pixels[: rows * _BLOCK, : columns * _BLOCK] < np.median(pixels) - _INK_CONTRAST
    blocks = ink.reshape(rows, _BLOCK, columns, _BLOCK).sum(axis=(1, 3)) >= _MIN_INK_PIXELS
    if not blocks.any():
        return pixels
    used_rows, used_columns = np.flatnonzero(blocks.any(axis=1)), np.flatnonzero(blocks.any(axis=0))
    top, left = (max(0, int(used[0]) * _BLOCK - _MARGIN) for used in (used_rows, used_columns))
    bottom, right = ((int(used[-1]) + 1) * _BLOCK + _MARGIN for used in (used_rows, used_columns))
    return pixels[top:bottom, left:right]


def _recognize(pixels: Pixels) -> list[str]:
    """Return the lines of text that macOS finds in an image."""
    import objc
    import Vision

    with objc.autorelease_pool():
        request = Vision.VNRecognizeTextRequest.alloc().init()
        request.setRecognitionLanguages_(["de-DE", "en-US"])
        request.setAutomaticallyDetectsLanguage_(True)
        handler = Vision.VNImageRequestHandler.alloc().initWithData_options_(_to_png(pixels), None)
        done, error = handler.performRequests_error_([request], None)
        if not done:
            raise RuntimeError(t("error.ocr", error=error.localizedDescription()))
        return [str(line.topCandidates_(1)[0].string()) for line in request.results()]


def _read_with_macos(page: PdfPage) -> str:
    lines = _recognize(_trim(_render(page, _DPI)))
    if not lines:
        # Dense small print and some sparse pages yield nothing as a whole, but do in strips.
        pixels = _trim(_render(page, _RETRY_DPI))
        for top in range(0, pixels.shape[0], _STRIP_PIXELS):
            strip = pixels[max(0, top - _STRIP_OVERLAP) : top + _STRIP_PIXELS]
            lines += _recognize(strip)
    return "\n".join(lines)


def read_scanned_page(page: PdfPage) -> str:
    """Return the text visible on a PDF page, or an empty string if there is none."""
    if _USE_MACOS:
        return _read_with_macos(page)
    image = _to_png(_render(page, _DPI, _MAX_MODEL_PIXELS))
    return _ask_about_image(t("vision.page_prompt"), image, _MAX_PAGE_TOKENS)
