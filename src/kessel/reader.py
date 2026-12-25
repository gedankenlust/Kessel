"""Put the stored sections of a document back together."""

from __future__ import annotations

from collections.abc import Sequence
from itertools import pairwise

from kessel.models import DocumentChunk

_MIN_OVERLAP = 10


def _overlap(before: str, after: str) -> int:
    """Return how many characters at the start of a section repeat the end of the last one."""
    for length in range(min(len(before), len(after)), _MIN_OVERLAP - 1, -1):
        if before.endswith(after[:length]):
            return length
    return 0


def join_chunks(chunks: Sequence[DocumentChunk]) -> tuple[str, dict[str, tuple[int, int]]]:
    """Return the text of a document and where each section is in it.

    Neighboring sections overlap, so the repeated part appears only once.
    """
    if not chunks:
        return "", {}
    is_table = chunks[0].source.lower().endswith(".csv")
    text = chunks[0].content
    spans = {chunks[0].id: (0, len(text))}
    for previous, chunk in pairwise(chunks):
        repeated = 0 if is_table else _overlap(previous.content, chunk.content)
        if not repeated:
            text += "\n"
        start = len(text) - repeated
        text += chunk.content[repeated:]
        spans[chunk.id] = (start, len(text))
    return text, spans
