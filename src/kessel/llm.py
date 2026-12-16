"""Thin wrapper around Ollama's chat endpoint."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import ollama

from kessel.config import get_settings

_MIN_CONTEXT = 8192
_MAX_CONTEXT = 65536
_ANSWER_TOKENS = 2048
# Conservative for German text; underestimating would silently cut off the prompt.
_CHARS_PER_TOKEN = 3


def _context_window(messages: Sequence[Mapping[str, Any]]) -> int:
    """Size the context to the prompt, because Ollama truncates longer input silently."""
    chars = sum(len(str(message.get("content", ""))) for message in messages)
    needed = chars // _CHARS_PER_TOKEN + _ANSWER_TOKENS
    window = _MIN_CONTEXT
    while window < needed and window < _MAX_CONTEXT:
        window *= 2
    return window


def ask(
    model: str,
    messages: Sequence[Mapping[str, Any]],
    *,
    schema: dict[str, Any] | None = None,
    temperature: float = 0.0,
    max_tokens: int | None = None,
) -> str:
    """Send messages to a local model and return its reply."""
    client = ollama.Client(host=get_settings().ollama_url)
    options: dict[str, Any] = {"temperature": temperature, "num_ctx": _context_window(messages)}
    if max_tokens is not None:
        options["num_predict"] = max_tokens
    response = client.chat(
        model=model,
        messages=messages,
        format=schema,
        think=False,
        options=options,
    )
    return (response.message.content or "").strip()


def list_models() -> list[str]:
    """Return the names of all installed models."""
    client = ollama.Client(host=get_settings().ollama_url, timeout=5)
    return sorted(
        model.model.removesuffix(":latest") for model in client.list().models if model.model
    )
