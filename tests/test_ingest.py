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


def _csv(tmp_path: Path, content: str, encoding: str = "utf-8") -> list[str]:
    path = tmp_path / "table.csv"
    path.write_bytes(content.encode(encoding))
    return [chunk.content for chunk in ingest_file(path)]


def test_table_values_keep_their_column_name(tmp_path: Path) -> None:
    # Without the names, the deposit would move into the place of the missing rent.
    assert _csv(tmp_path, "Name;Flat;Rent;Deposit\nMiller;1a;650;1950\nSmith;2b;;2400\n") == [
        "Name | Flat | Rent | Deposit",
        "Name: Miller | Flat: 1a | Rent: 650 | Deposit: 1950",
        "Name: Smith | Flat: 2b | Deposit: 2400",
    ]


def test_first_data_row_is_not_mistaken_for_column_names(tmp_path: Path) -> None:
    assert _csv(tmp_path, "Miller;1a;650;1950\nSmith;2b;;2400\nJones;3c;700;2100\n") == [
        "Miller | 1a | 650 | 1950",
        "Smith | 2b | – | 2400",
        "Jones | 3c | 700 | 2100",
    ]


def test_bank_exports_with_a_preamble_and_years_as_columns(tmp_path: Path) -> None:
    rows = (
        "sep=;\nAccount:;DE12;;\n;;;\nDate;Payee;Amount;Currency\n02.01.2024;Landlord;-650,00;EUR\n"
    )
    assert _csv(tmp_path, rows)[-1] == (
        "Date: 02.01.2024 | Payee: Landlord | Amount: -650,00 | Currency: EUR"
    )
    rows = "Month;2023;2024\nJanuary;100;120\nFebruary;90;\n"
    assert _csv(tmp_path, rows)[-1] == "Month: February | 2023: 90"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "cp1252", "utf-16"])
def test_umlauts_survive_in_every_common_encoding(tmp_path: Path, encoding: str) -> None:
    path = tmp_path / "note.txt"
    path.write_bytes("Küche für 300 € geprüft".encode(encoding))
    assert extract_text(path) == "Küche für 300 € geprüft"
    assert _csv(tmp_path, "Müller;Köln\n", encoding) == ["Müller | Köln"]


def test_one_damaged_character_does_not_garble_the_rest(tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_bytes("Küche ".encode() + b"\xff" + " für Müller".encode())
    assert extract_text(path) == "Küche \ufffd für Müller"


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


def test_sentences_on_web_pages_stay_in_one_line(tmp_path: Path) -> None:
    path = tmp_path / "page.html"
    path.write_text(
        "<main><!-- hidden --><p>This is <b>very</b>\n <a href='x'>important</a>.</p>"
        "<ul><li>one</li><li>two</li></ul>"
        "<table><tr><th>City</th><th>Rooms</th><th>Price</th></tr>"
        "<tr><td>Bonn</td><td></td><td>80 €</td></tr></table>After</main>",
        encoding="utf-8",
    )
    assert [line for line in extract_text(path).splitlines() if line] == [
        "This is very important.",
        "one",
        "two",
        "City | Rooms | Price",
        "City: Bonn | Price: 80 €",
        "After",
    ]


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
