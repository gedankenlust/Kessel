"""Tests for text extraction and chunking."""

from pathlib import Path

import pytest
from docx import Document

from kessel.ingest import (
    chunk_text,
    extract_text,
    ingest_file,
    ingest_text,
    is_supported,
    iter_files,
)


def test_long_text_has_no_fragments_at_the_end() -> None:
    text = " ".join(f"Sentence number {i} is about pumps." for i in range(100))
    chunks = chunk_text(text, source="test", chunk_size=800, chunk_overlap=100)
    assert len(chunks) == 5
    assert all(len(chunk.content) > 200 for chunk in chunks)
    assert not any(chunks[-1].content in chunk.content for chunk in chunks[:-1])


def test_chunks_cover_the_whole_text_in_order() -> None:
    words = [f"word{i}" for i in range(500)]
    chunks = chunk_text(" ".join(words), source="test", chunk_size=300, chunk_overlap=50)
    found = {word for chunk in chunks for word in chunk.content.split()}
    assert set(words) <= found
    assert [chunk.index for chunk in chunks] == list(range(len(chunks)))


@pytest.mark.parametrize(("size", "overlap"), [(1, 0), (5, 100), (50, 50), (10, 9)])
def test_extreme_chunk_settings_terminate(size: int, overlap: int) -> None:
    assert chunk_text("a b c d e f " * 20, source="x", chunk_size=size, chunk_overlap=overlap)


def test_short_text_is_one_chunk() -> None:
    assert [chunk.content for chunk in chunk_text("Short.", source="x")] == ["Short."]
    assert chunk_text("  \n ", source="x") == []


def test_notes_get_distinct_sources_with_a_readable_title() -> None:
    first, second = ingest_text("# Shopping\nmilk"), ingest_text("Call Anna")
    assert first[0].source != second[0].source
    assert first[0].source.startswith("note://")
    assert first[0].source.endswith("/Shopping")


def test_csv_rows_are_separate_chunks(tmp_path: Path) -> None:
    path = tmp_path / "people.csv"
    path.write_text("Name;Phone\nMüller;030 1111\nSchulze;030 2222\n", encoding="utf-8")
    assert [chunk.content for chunk in ingest_file(path)] == [
        "Name | Phone",
        "Müller | 030 1111",
        "Schulze | 030 2222",
    ]


def test_docx_includes_tables_in_reading_order(tmp_path: Path) -> None:
    document = Document()
    document.add_paragraph("Before")
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Tap", "310 Euro"
    document.add_paragraph("After")
    document.save(str(tmp_path / "offer.docx"))
    assert extract_text(tmp_path / "offer.docx") == "Before\nTap | 310 Euro\nAfter"


def test_html_files_are_reduced_to_their_content(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text("<title>T</title><nav>Menu</nav><main>Text</main><script>x()</script>")
    assert extract_text(path) == "# T\n\nText"


def test_unsupported_and_missing_files_are_rejected(tmp_path: Path) -> None:
    (tmp_path / "old.doc").write_bytes(b"x")
    assert not is_supported(tmp_path / "old.doc")
    with pytest.raises(ValueError):
        extract_text(tmp_path / "old.doc")
    with pytest.raises(FileNotFoundError):
        extract_text(tmp_path / "missing.txt")


def test_folder_walk_skips_hidden_and_generated_content(tmp_path: Path) -> None:
    for name in ("b.txt", "a.txt", ".hidden", "node_modules/x.js", ".git/config", "sub/c.md"):
        path = tmp_path / "docs" / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_text("x")
    folder = tmp_path / "docs"
    found = [str(path.relative_to(folder)) for path in iter_files(folder)]
    assert found == ["a.txt", "b.txt", str(Path("sub/c.md"))]
