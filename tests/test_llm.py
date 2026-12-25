"""Tests for requests to the chat model."""

from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import pytest

from kessel import llm
from kessel.llm import Cancelled, ask


class FakeOllama:
    """Streams prepared pieces and remembers the options it was called with."""

    def __init__(self) -> None:
        self.pieces: list[str] = ["Hello", " world"]
        self.calls: list[dict[str, Any]] = []
        self.sent = 0
        self.closed = False

    def chat(self, **kwargs: Any) -> Iterator[Any]:
        self.calls.append(kwargs["options"])
        try:
            for piece in self.pieces:
                self.sent += 1
                yield SimpleNamespace(message=SimpleNamespace(content=piece))
        finally:
            self.closed = True


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeOllama:
    fake = FakeOllama()
    monkeypatch.setattr(llm.ollama, "Client", lambda **_: fake)
    monkeypatch.setattr(llm, "_windows", {})
    return fake


def _message(length: int) -> list[dict[str, str]]:
    return [{"role": "user", "content": "x" * length}]


def test_pieces_are_joined(fake: FakeOllama) -> None:
    assert ask("model", _message(5)) == "Hello world"
    assert "num_predict" not in fake.calls[0]


def test_cancelling_stops_the_model(fake: FakeOllama) -> None:
    fake.pieces = ["a"] * 100
    with pytest.raises(Cancelled):
        ask("model", _message(5), is_cancelled=lambda: fake.sent == 3)
    assert fake.sent == 3
    assert fake.closed


def test_short_replies_leave_room_for_thinking(fake: FakeOllama) -> None:
    # A model that thinks sends steps without content first; they do not use up the limit.
    fake.pieces = [""] * 50 + ["a"] * 50
    assert ask("model", _message(5), max_tokens=10) == "a" * 10
    assert fake.calls[0]["num_predict"] > 1000
    assert fake.closed


def test_context_never_shrinks_while_the_model_is_loaded(
    fake: FakeOllama, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = 1000.0
    monkeypatch.setattr(llm.time, "monotonic", lambda: now)
    ask("model", _message(60_000))
    ask("model", _message(5))
    ask("other", _message(5))
    now += 3600  # Ollama has unloaded the model by now.
    ask("model", _message(5))
    large, kept, other, fresh = (call["num_ctx"] for call in fake.calls)
    assert kept == large > other == fresh
