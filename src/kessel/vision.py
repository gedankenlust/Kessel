"""Texterkennung aus Bildern mittels Ollama (Vision-Modell)."""

from __future__ import annotations

from pathlib import Path

import ollama

from kessel.config import get_settings


def extract_text_from_image(path: Path) -> str:
    """Extrahiert den Text aus einem Bild über ein Ollama Vision-Modell."""
    settings = get_settings()
    client = ollama.Client(host=settings.ollama_url)

    try:
        models = client.list()
        model_names = [getattr(m, "model", "") for m in models.get("models", [])]
        vision_model = settings.vision_model

        if not any(m.startswith(vision_model) for m in model_names):
            raise RuntimeError(
                f"Das Vision-Modell '{vision_model}' wurde nicht gefunden. "
                f"Bitte lade es herunter: 'ollama pull {vision_model}'"
            )

        with path.open("rb") as f:
            image_data = f.read()

        response = client.chat(
            model=vision_model,
            messages=[
                {
                    "role": "user",
                    "content": "Bitte extrahiere den gesamten Text aus diesem Bild. Antworte nur mit dem erkannten Text, ohne weitere Erklärungen.",
                    "images": [image_data],
                }
            ],
        )

        extracted_text = str(response.get("message", {}).get("content", "")).strip()
        return extracted_text
    except Exception as exc:
        raise RuntimeError(f"Fehler bei der Texterkennung (OCR): {exc}") from exc
