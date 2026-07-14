"""Tests für Ingestion und Chunking."""

from pathlib import Path

import pytest

from kessel.ingest import chunk_text, extract_text, ingest_directory, ingest_file, ingest_text


def test_extract_text_plain(tmp_path: Path) -> None:
    file_path = tmp_path / "note.md"
    file_path.write_text("# Hallo\n\nDas ist ein Test.")
    assert extract_text(file_path) == "# Hallo\n\nDas ist ein Test."


def test_chunk_text_splits_on_paragraphs() -> None:
    text = "\n\n".join([f"Absatz {i}" for i in range(10)])
    chunks = chunk_text(text, source="test", chunk_size=50, chunk_overlap=5)
    assert len(chunks) > 1
    assert all(c.source == "test" for c in chunks)
    assert chunks[0].index == 0


def test_chunk_text_short_text_single_chunk() -> None:
    text = "Kurzer Text."
    chunks = chunk_text(text, source="test", chunk_size=1000)
    assert len(chunks) == 1
    assert chunks[0].content == "Kurzer Text."


def test_ingest_text() -> None:
    chunks = ingest_text("Erster Satz. Zweiter Satz. Dritter Satz.", source="cli")
    assert len(chunks) >= 1
    assert chunks[0].source == "cli"


def test_ingest_file(tmp_path: Path) -> None:
    file_path = tmp_path / "doc.txt"
    file_path.write_text("Line one.\nLine two.\nLine three.")
    chunks = ingest_file(file_path)
    assert len(chunks) >= 1
    assert all(str(file_path.resolve()) == c.source for c in chunks)


def test_ingest_directory(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("Alpha")
    (tmp_path / "b.md").write_text("Beta")
    chunks = ingest_directory(tmp_path)
    contents = " ".join(c.content for c in chunks)
    assert "Alpha" in contents
    assert "Beta" in contents


def test_extract_csv(tmp_path: Path) -> None:
    file_path = tmp_path / "data.csv"
    file_path.write_text("Name,Alter,Ort\nAlice,30,Berlin\nBob,25,München\n")
    text = extract_text(file_path)
    assert "Alice" in text
    assert "Berlin" in text
    assert "München" in text


def test_extract_text_unsupported(tmp_path: Path) -> None:
    file_path = tmp_path / "image.png"
    file_path.write_bytes(b"\x89PNG")
    with pytest.raises(ValueError):
        extract_text(file_path)
