"""Tests for putting documents back together."""

import pytest

from kessel.ingest import ingest_text
from kessel.models import DocumentChunk
from kessel.reader import join_chunks


def _chunks(*contents: str, source: str = "/docs/a.txt") -> list[DocumentChunk]:
    return [
        DocumentChunk(id=str(index), content=content, source=source, index=index)
        for index, content in enumerate(contents)
    ]


def test_repeated_text_between_sections_appears_once() -> None:
    text, spans = join_chunks(
        _chunks("The first part and the overlap", "and the overlap goes on here.")
    )
    assert text == "The first part and the overlap goes on here."
    assert text[slice(*spans["1"])] == "and the overlap goes on here."


def test_sections_without_overlap_start_on_a_new_line() -> None:
    text, spans = join_chunks(_chunks("One.", "Two."))
    assert text == "One.\nTwo."
    assert text[slice(*spans["1"])] == "Two."
    assert join_chunks([]) == ("", {})


def test_equal_table_rows_are_not_mistaken_for_an_overlap() -> None:
    text, _ = join_chunks(_chunks("name: same, value: 1", "name: same, value: 1", source="/t.csv"))
    assert text.count("value: 1") == 2


@pytest.mark.parametrize("separator", [" ", "\n", "\n\n"])
def test_long_text_survives_splitting_and_joining(separator: str) -> None:
    original = separator.join(f"Sentence number {number} is here." for number in range(300))
    chunks = ingest_text(original)
    text, spans = join_chunks(chunks)
    assert len(chunks) > 5
    assert text.split() == original.split()
    assert all(text[slice(*spans[chunk.id])] == chunk.content for chunk in chunks)
