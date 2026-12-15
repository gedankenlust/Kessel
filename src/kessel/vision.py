"""Read images with a local vision model."""

from __future__ import annotations

from pathlib import Path

from kessel.config import get_settings
from kessel.i18n import t
from kessel.llm import ask


def extract_text_from_image(path: Path) -> str:
    """Transcribe the text in an image and describe what it shows."""
    model = get_settings().vision_model
    message = {"role": "user", "content": t("vision.prompt"), "images": [path.read_bytes()]}
    try:
        return ask(model, [message])
    except Exception as exc:
        raise RuntimeError(t("error.vision", model=model, error=exc)) from exc
