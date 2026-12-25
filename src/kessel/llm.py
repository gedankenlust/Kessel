"""Thin wrapper around Ollama's chat endpoint."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from typing import Any

import ollama

from kessel.config import get_settings

_MIN_CONTEXT = 8192
_MAX_CONTEXT = 65536
_ANSWER_TOKENS = 2048
# Some models reason before every reply, even when asked not to. Ollama counts that towards
# the token limit, so without room of its own a short reply would be cut off before it begins.
_THINKING_TOKENS = 4096
# Conservative for German text; underestimating would silently cut off the prompt.
_CHARS_PER_TOKEN = 3
# Ollama unloads an idle model after five minutes.
_UNLOAD_SECONDS = 300

_windows: dict[str, tuple[int, float]] = {}
_windows_lock = threading.Lock()


class Cancelled(Exception):
    """Raised when the user stopped a running request."""


def _context_window(messages: Sequence[Mapping[str, Any]]) -> int:
    """Size the context to the prompt, because Ollama truncates longer input silently."""
    chars = sum(len(str(message.get("content", ""))) for message in messages)
    needed = chars // _CHARS_PER_TOKEN + _ANSWER_TOKENS + _THINKING_TOKENS
    window = _MIN_CONTEXT
    while window < needed and window < _MAX_CONTEXT:
        window *= 2
    return window


def _stable_window(model: str, needed: int) -> int:
    """Never shrink the context of a loaded model.

    Ollama loads a model again whenever its context size changes, which takes a large model
    a minute or more.
    """
    now = time.monotonic()
    with _windows_lock:
        window, used = _windows.get(model, (0, now))
        if now - used < _UNLOAD_SECONDS:
            needed = max(needed, window)
        _windows[model] = (needed, now)
    return needed


def ask(
    model: str,
    messages: Sequence[Mapping[str, Any]],
    *,
    schema: dict[str, Any] | None = None,
    temperature: float = 0.0,
    max_tokens: int | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> str:
    """Send messages to a local model and return its reply.

    ``max_tokens`` limits the visible reply only. The reply is streamed, so that a
    cancelled request stops the model instead of letting it finish unseen.
    """
    client = ollama.Client(host=get_settings().ollama_url)
    window = _stable_window(model, _context_window(messages))
    options: dict[str, Any] = {"temperature": temperature, "num_ctx": window}
    if max_tokens is not None:
        options["num_predict"] = max_tokens + _THINKING_TOKENS
    parts: list[str] = []
    stream: Any = client.chat(
        model=model, messages=messages, format=schema, think=False, options=options, stream=True
    )
    with closing(stream):
        for step in stream:
            if is_cancelled is not None and is_cancelled():
                raise Cancelled
            if step.message.content:
                parts.append(step.message.content)
            # Ollama sends about one token per step.
            if max_tokens is not None and len(parts) >= max_tokens:
                break
    _stable_window(model, window)  # The model stays loaded from now on, not from the start.
    return "".join(parts).strip()


def list_models() -> list[str]:
    """Return the names of all installed models."""
    client = ollama.Client(host=get_settings().ollama_url, timeout=5)
    return sorted(
        model.model.removesuffix(":latest") for model in client.list().models if model.model
    )
