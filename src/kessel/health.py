"""Health checks for Ollama and required models."""

from __future__ import annotations

import ollama

from kessel.config import get_settings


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

    available = {m.model for m in response.models}
    missing = [m for m in required if m not in available]
    return not missing, sorted(missing), None
