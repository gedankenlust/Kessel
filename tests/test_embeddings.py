"""Tests for the texts handed to the embedding model."""

import pytest

from kessel.embeddings import EmbeddingClient
from kessel.evidence import source_title
from kessel.models import DocumentChunk


@pytest.mark.parametrize(
    ("source", "title"),
    [
        ("/Users/me/bills/Telekom_2023-05.pdf", "Telekom 2023 05"),
        ("note://12ab34/Shopping list", "Shopping list"),
        ("https://example.com/garden/heat-pump.html", "garden heat pump html"),
        ("https://example.com", ""),
    ],
)
def test_titles_contain_words_but_no_local_folders(source: str, title: str) -> None:
    assert source_title(source) == title


@pytest.mark.parametrize(
    ("model", "expected"),
    [
        ("embeddinggemma", "title: Telekom | text: 39.95 {Euro}"),
        ("some-other-model", "Telekom\n39.95 {Euro}"),
    ],
)
def test_sections_are_embedded_with_their_title(
    monkeypatch: pytest.MonkeyPatch, model: str, expected: str
) -> None:
    sent: list[str] = []

    def embed(_: object, texts: list[str], _retries: int) -> list[list[float]]:
        sent.extend(texts)
        return [[1.0] for _text in texts]

    monkeypatch.setattr(EmbeddingClient, "_embed", embed)
    chunk = DocumentChunk(id="1", source="/Telekom.pdf", content="39.95 {Euro}", index=0)
    assert EmbeddingClient(model=model).embed_documents([chunk]) == [[1.0]]
    assert sent == [expected]
