"""Health checks for Ollama and required models."""

from __future__ import annotations

import ollama

from kessel.config import get_settings


def _model_matches(required: str, available: set[str]) -> bool:
    """True if a required model name is present, with or without a :tag suffix."""
    if required in available:
        return True
    return any(a == required or a.startswith(f"{required}:") for a in available)


def check_ollama_health() -> tuple[bool, list[str], str | None]:
    """Check whether Ollama is reachable and required models are present.

    Returns:
        A tuple of (healthy, missing_models, error_message).
        * healthy is True when Ollama is reachable and all models exist.
        * missing_models contains model names that are not installed.
        * error_message describes a connection or API error, if any.
    """
    settings = get_settings()
    required = {settings.embedding_model, settings.chat_model}

    try:
        client = ollama.Client(host=settings.ollama_url)
        response = client.list()
    except Exception as exc:
        return False, sorted(required), f"Could not reach Ollama at {settings.ollama_url}: {exc}"

    available = {m.model for m in response.models if m.model}
    missing = [m for m in required if not _model_matches(m, available)]
    return not missing, sorted(missing), None
