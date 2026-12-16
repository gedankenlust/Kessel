"""Document ingestion: extraction, normalization and chunking."""

from __future__ import annotations

import csv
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
from bs4 import BeautifulSoup
from docx import Document as DocxDocument
from docx.table import Table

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


def _extract_docx(path: Path) -> str:
    parts: list[str] = []
    for block in DocxDocument(str(path)).iter_inner_content():
        if isinstance(block, Table):
            # Merged cells repeat in row.cells, so duplicates within a row are dropped.
            parts.extend(
                " | ".join(
                    dict.fromkeys(cell.text.strip() for cell in row.cells if cell.text.strip())
                )
                for row in block.rows
            )
        else:
            parts.append(block.text)
    return "\n".join(parts)


def _read_csv(path: Path) -> list[str]:
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        sample = handle.read(8192)
        handle.seek(0)
        try:
            dialect: type[csv.Dialect] | csv.Dialect = csv.Sniffer().sniff(sample, ",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows = [[cell.strip() for cell in row] for row in csv.reader(handle, dialect)]
    return [line for row in rows if (line := " | ".join(cell for cell in row if cell))]


def _html_to_text(markup: str | bytes) -> str:
    soup = BeautifulSoup(markup, "html.parser")
    for element in soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
        element.decompose()
    title = soup.title.string.strip() if soup.title and soup.title.string else ""
    main = soup.find("main") or soup.find("article") or soup.find("body") or soup
    text = main.get_text(separator="\n", strip=True)
    return f"# {title}\n\n{text}" if title else text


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
        return path.read_text(encoding="utf-8-sig", errors="replace")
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
