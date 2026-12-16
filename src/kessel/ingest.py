"""Document ingestion: extraction, normalization and chunking."""

from __future__ import annotations

import codecs
import csv
import io
import ipaddress
import os
import re
import socket
from collections.abc import Callable, Iterator
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from urllib.parse import urljoin, urlparse

import pypdfium2 as pdfium
import requests
from bs4 import BeautifulSoup, Comment
from docx import Document as DocxDocument
from docx.table import Table, _Row

from kessel.config import get_settings
from kessel.i18n import t
from kessel.models import DocumentChunk

_TEXT_EXTENSIONS = frozenset(
    [
        ".txt",
        ".md",
        ".markdown",
        ".rst",
        ".log",
        ".tex",
        ".org",
        ".py",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".css",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
        ".xml",
        ".sh",
        ".bash",
        ".zsh",
        ".fish",
        ".rb",
        ".go",
        ".rs",
        ".java",
        ".kt",
        ".c",
        ".cpp",
        ".h",
        ".hpp",
        ".cs",
        ".swift",
        ".php",
        ".sql",
        ".r",
        ".scala",
        ".pl",
        ".pm",
        ".lua",
        ".dart",
        ".vue",
        ".svelte",
    ]
)
_HTML_EXTENSIONS = frozenset({".html", ".htm"})
_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"})
SUPPORTED_EXTENSIONS = (
    _TEXT_EXTENSIONS | _HTML_EXTENSIONS | _IMAGE_EXTENSIONS | {".pdf", ".docx", ".csv"}
)

# Generated or vendored content that would drown the user's own files.
_SKIPPED_DIRECTORIES = frozenset(
    {"node_modules", "__pycache__", "venv", "env", "dist", "build", "target", "site-packages"}
)

_MAX_FILE_BYTES = 256 * 1024 * 1024
_URL_MAX_BYTES = 10 * 1024 * 1024
_MAX_REDIRECTS = 5
_NOTE_TITLE_CHARS = 60
# Scanner apps add a short text layer such as a watermark or page number to their images.
_SCAN_LABEL_CHARS = 50

_HTML_BLOCKS = re.compile(
    r"^(?:address|article|blockquote|br|dd|div|dl|dt|fieldset|figcaption|figure|form|h[1-6]|hr|li|main|"
    r"ol|p|pre|section|table|td|th|tr|ul)$"
)
# The list or table around these already ends the line.
_HTML_ITEMS = frozenset({"br", "dd", "dt", "li", "td", "th", "tr"})

_NUMBER_RE = re.compile(r"(?:[A-Z]{3}|[€$£])?\s*[-+(]*\d[\d\s.,:/'()+-]*(?:[%€$£]|[A-Z]{3}|Euro)?")
_YEAR_RE = re.compile(r"(?:19|20)\d\d")
_MAX_HEADER_POSITION = 20
# Rows with two cells explain themselves, and often there is no header: "Rent | 650".
_MIN_LABELED_COLUMNS = 3
_EMPTY_CELL = "–"

Progress = Callable[[int, int], None]


def is_supported(path: Path) -> bool:
    """Return whether Kessel can read this file type."""
    return path.suffix.lower() in SUPPORTED_EXTENSIONS


def iter_files(directory: Path) -> Iterator[Path]:
    """Walk a folder in stable order, skipping hidden, generated and vendored folders."""
    for root, folders, files in os.walk(directory):
        folders[:] = sorted(
            name
            for name in folders
            if not name.startswith(".") and name not in _SKIPPED_DIRECTORIES
        )
        for name in sorted(files):
            if not name.startswith("."):
                yield Path(root) / name


def _is_scanned(page: pdfium.PdfPage, text: str) -> bool:
    """Return whether the visible text of a page is missing from its text layer."""
    if len(text) > _SCAN_LABEL_CHARS:
        return False
    if not text:
        return next(page.get_objects(), None) is not None
    images = page.get_objects(filter=[pdfium.raw.FPDF_PAGEOBJ_IMAGE])
    bounds = [image.get_bounds() for image in images]
    covered = sum((right - left) * (top - bottom) for left, bottom, right, top in bounds)
    width, height = page.get_size()
    return bool(covered > width * height / 2)


def _extract_pdf(path: Path, progress: Progress | None = None) -> str:
    pages: list[str] = []
    with closing(pdfium.PdfDocument(path)) as document:
        for number, page in enumerate(document, start=1):
            text = page.get_textpage().get_text_bounded().strip()
            if _is_scanned(page, text):
                from kessel.vision import read_scanned_page

                if progress is not None:
                    progress(number, len(document))
                text = read_scanned_page(page) or text
            pages.append(text)
    text = "\n\n".join(pages).replace("\r\n", "\n")
    if not text.strip():
        raise ValueError(t("error.pdf_without_text"))
    return text


def _decode(data: bytes) -> str:
    """Decode a text file, including those that older Windows programs and Excel write."""
    if data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        # A single damaged character does not make a UTF-8 file a Windows file.
        readable = data.decode("utf-8-sig", errors="ignore")
        if not readable.isascii():
            return data.decode("utf-8-sig", errors="replace")
        return data.decode("cp1252", errors="replace")


def _is_number(cell: str) -> bool:
    """Return whether a cell holds an amount, a date, a phone number or the like."""
    return _NUMBER_RE.fullmatch(cell) is not None


def _is_header(row: list[str], below: list[list[str]]) -> bool:
    """Return whether a row names the columns of the rows below it.

    The sure sign is a name above a column of numbers. Without one, the row stays ordinary
    data: treating a person as a column name would be worse than a missing label.
    """
    named = False
    for column, name in enumerate(row):
        values = [other[column] for other in below if column < len(other) and other[column]]
        numbers = sum(_is_number(value) for value in values)
        if not name or numbers * 2 <= len(values):
            continue
        is_year = _YEAR_RE.fullmatch(name) and not all(map(_YEAR_RE.fullmatch, values))
        if _is_number(name) and not is_year:
            return False
        named = True
    return named


def _table_lines(rows: list[list[str]]) -> list[str]:
    """Write one line per table row, so that every value keeps its meaning on its own."""
    rows = [cells for row in rows if any(cells := [" ".join(cell.split()) for cell in row])]
    filled = [sum(map(bool, row)) for row in rows]
    header: list[str] = []
    lines: list[str] = []
    for position, row in enumerate(rows):
        # Exports often start with a few lines about the file itself.
        if (
            not header
            and position < _MAX_HEADER_POSITION
            and filled[position] >= max(_MIN_LABELED_COLUMNS, max(filled) - 1)
            and _is_header(row, rows[position + 1 :])
        ):
            header = row
            lines.append(" | ".join(filter(None, row)))
            continue
        while not row[-1]:
            row.pop()
        if header:
            names = header + [""] * (len(row) - len(header))
            cells = [
                f"{name}: {cell}" if name else cell
                for name, cell in zip(names, row, strict=False)
                if cell
            ]
        else:
            cells = [cell or _EMPTY_CELL for cell in row]
        lines.append(" | ".join(cells))
    return lines


def _docx_cells(row: _Row) -> list[str]:
    # Merged cells appear once per column they span.
    cells = {id(cell._tc): cell.text for cell in row.cells}
    return list(cells.values())


def _extract_docx(path: Path) -> str:
    parts: list[str] = []
    for block in DocxDocument(str(path)).iter_inner_content():
        if isinstance(block, Table):
            parts.extend(_table_lines([_docx_cells(row) for row in block.rows]))
        else:
            parts.append(block.text)
    return "\n".join(parts)


def _read_csv(path: Path) -> list[str]:
    text = _decode(path.read_bytes())
    # Excel's hint about the separator is not content.
    text = re.sub(r"\Asep=.\r?\n", "", text)
    try:
        dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(text[:8192], ",;\t|")
    except csv.Error:
        dialect = csv.excel
    return _table_lines(list(csv.reader(io.StringIO(text, newline=""), dialect)))


def _html_to_text(markup: str | bytes) -> str:
    soup = BeautifulSoup(markup, "html.parser")
    for element in soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
        element.decompose()
    title = soup.title.get_text().strip() if soup.title else ""
    main = soup.find("main") or soup.find("article") or soup.find("body") or soup

    # Only blocks start a new line. Bold words and links stay within their sentence.
    for text in main.find_all(string=True):
        if isinstance(text, Comment):
            text.extract()
        elif text.find_parent("pre") is None:
            text.replace_with(re.sub(r"\s+", " ", text))
    for table in main.find_all("table"):
        if table.find("table") is None:
            rows = [
                [cell.get_text(" ") for cell in row.find_all(["td", "th"])]
                for row in table.find_all("tr")
            ]
            table.replace_with("\n" + "\n".join(_table_lines(rows)) + "\n")
    for element in main.find_all(_HTML_BLOCKS):
        element.insert_before("\n")
        if element.name not in _HTML_ITEMS:
            element.insert_after("\n")
    content = normalize_text(main.get_text())
    return f"# {title}\n\n{content}" if title else content


def extract_text(path: Path, progress: Progress | None = None) -> str:
    """Extract the text of a file. Progress counts the pages of a scanned PDF."""
    if not path.is_file():
        raise FileNotFoundError(t("error.file_not_found", path=path))

    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _extract_pdf(path, progress)
    if suffix == ".docx":
        return _extract_docx(path)
    if suffix == ".csv":
        return "\n".join(_read_csv(path))
    if suffix in _IMAGE_EXTENSIONS:
        from kessel.vision import extract_text_from_image

        return extract_text_from_image(path)
    if suffix in _HTML_EXTENSIONS:
        return _html_to_text(path.read_bytes())
    if suffix in _TEXT_EXTENSIONS:
        return _decode(path.read_bytes())
    raise ValueError(t("error.unsupported_format", suffix=suffix or path.name))


def normalize_text(text: str) -> str:
    """Trim lines and collapse repeated blank lines."""
    text = "\n".join(line.strip() for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _make_chunk(source: str, index: int, content: str) -> DocumentChunk:
    digest = sha256(f"{source}:{index}:{content}".encode()).hexdigest()[:16]
    return DocumentChunk(id=digest, source=source, content=content, index=index)


def chunk_text(
    text: str,
    source: str,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[DocumentChunk]:
    """Split text into overlapping chunks, preferably at paragraph or sentence boundaries."""
    settings = get_settings()
    size = max(1, chunk_size if chunk_size is not None else settings.chunk_size)
    overlap = max(0, chunk_overlap if chunk_overlap is not None else settings.chunk_overlap)
    overlap = min(overlap, size // 2)

    text = normalize_text(text)
    chunks: list[DocumentChunk] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            for separator in ("\n\n", ". ", "? ", "! ", "\n", " "):
                position = text.rfind(separator, start + size // 2, end)
                if position != -1:
                    end = position + len(separator.rstrip())
                    break

        content = text[start:end].strip()
        if content:
            chunks.append(_make_chunk(source, len(chunks), content))
        if end >= len(text):
            break

        next_start = max(start + 1, end - overlap)
        # Begin the overlap at a word boundary instead of in the middle of a word.
        if not text[next_start - 1].isspace():
            space = text.find(" ", next_start, end)
            next_start = space + 1 if space != -1 else next_start
        start = next_start
    return chunks


def ingest_file(path: Path, progress: Progress | None = None) -> list[DocumentChunk]:
    """Read a file and split it into chunks."""
    source = str(path.resolve())
    size = path.stat().st_size
    if size > _MAX_FILE_BYTES:
        raise ValueError(
            t(
                "error.file_too_large",
                name=path.name,
                size=f"{size / 1024 / 1024:.0f}",
                limit=_MAX_FILE_BYTES // 1024 // 1024,
            )
        )
    if path.suffix.lower() == ".csv":
        # One chunk per row keeps every entry independently retrievable.
        return [_make_chunk(source, index, row) for index, row in enumerate(_read_csv(path))]
    return chunk_text(extract_text(path, progress), source=source)


def ingest_text(text: str, source: str | None = None) -> list[DocumentChunk]:
    """Split a free-form note; its first line becomes the title."""
    text = normalize_text(text)
    if not text:
        return []
    if source is None:
        title = re.sub(r"[/\\#]+", " ", text.splitlines()[0]).strip()
        if len(title) > _NOTE_TITLE_CHARS:
            title = title[:_NOTE_TITLE_CHARS].rsplit(" ", 1)[0] + "…"
        source = f"note://{sha256(text.encode()).hexdigest()[:12]}/{title or 'note'}"
    return chunk_text(text, source=source)


def _is_public_ip(value: str) -> bool:
    """Return whether an address is publicly routable."""
    try:
        address = ipaddress.ip_address(value.split("%")[0])
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast


def _resolve_ips(hostname: str) -> list[str]:
    try:
        return [str(info[4][0]) for info in socket.getaddrinfo(hostname, None)]
    except (socket.gaierror, UnicodeError):
        return []


def _require_public_url(url: str) -> None:
    """Reject anything that is not a public web address, so pages cannot reach the local network."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError(t("error.url_invalid", url=url))
    addresses = _resolve_ips(parsed.hostname)
    if not addresses:
        raise ValueError(t("error.url_unresolved", host=parsed.hostname))
    if not all(_is_public_ip(address) for address in addresses):
        raise ValueError(t("error.url_private", host=parsed.hostname))


def fetch_url(url: str, timeout: int = 15, max_bytes: int = _URL_MAX_BYTES) -> str:
    """Download a web page and return its readable text."""
    target = url
    try:
        # Redirects are followed by hand so every hop is checked before it is requested.
        for _ in range(_MAX_REDIRECTS + 1):
            _require_public_url(target)
            with requests.get(
                target,
                timeout=timeout,
                headers={"User-Agent": "Mozilla/5.0 (compatible; Kessel)"},
                stream=True,
                allow_redirects=False,
            ) as response:
                if response.is_redirect:
                    target = urljoin(target, response.headers["Location"])
                    continue
                response.raise_for_status()
                content_type = (response.headers.get("Content-Type") or "").lower()
                if content_type and not (
                    content_type.startswith("text/") or "html" in content_type
                ):
                    raise ValueError(t("error.url_content_type", type=content_type))
                content = bytearray()
                for block in response.iter_content(chunk_size=65536):
                    content += block
                    if len(content) > max_bytes:
                        raise ValueError(t("error.url_too_large", limit=max_bytes // 1024 // 1024))
                return normalize_text(_html_to_text(bytes(content)))
    except requests.RequestException as exc:
        raise ValueError(t("error.url_failed", url=url, error=exc)) from exc
    raise ValueError(t("error.url_redirects", url=url))


def is_url(text: str) -> bool:
    """Return whether a string looks like a web address."""
    parsed = urlparse(text)
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def ingest_url(url: str) -> list[DocumentChunk]:
    """Import a web page."""
    return chunk_text(fetch_url(url), source=url)
