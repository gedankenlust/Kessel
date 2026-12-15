"""Checks whether Ollama and the configured models are available."""

from __future__ import annotations

from kessel.config import get_settings
from kessel.llm import list_models


def _is_installed(model: str, installed: list[str]) -> bool:
    return model.removesuffix(":latest") in installed


def check_ollama_health() -> tuple[list[str], str | None]:
    """Return the missing required models and a connection error, if any."""
    settings = get_settings()
    required = dict.fromkeys([settings.embedding_model, settings.chat_model])
    try:
        installed = list_models()
    except Exception as exc:
        return [], str(exc)
    return [model for model in required if not _is_installed(model, installed)], None
