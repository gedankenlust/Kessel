"""Dokumenten-Ingestion: Extraktion, Normalisierung und Chunking."""

from __future__ import annotations

import csv
import ipaddress
import re
import socket
from pathlib import Path
from typing import Protocol
from urllib.parse import urlparse

import fitz  # PyMuPDF
import requests
from bs4 import BeautifulSoup
from docx import Document as DocxDocument

from kessel.config import get_settings
from kessel.models import DocumentChunk


class TextExtractor(Protocol):
    """Protokoll für dateitypspezifische Text-Extraktoren."""

    def can_handle(self, path: Path) -> bool:
        """True, wenn der Extraktor für diese Datei zuständig ist."""
        ...

    def extract(self, path: Path) -> str:
        """Liest den Textinhalt der Datei aus."""
        ...


class PlainTextExtractor:
    """Extraktor für reine Textdateien (md, txt, Code, etc.)."""

    EXTENSIONS = {
        ".txt",
        ".md",
        ".markdown",
        ".py",
        ".js",
        ".jsx",
        ".ts",
        ".tsx",
        ".html",
        ".htm",
        ".css",
        ".json",
        ".yaml",
        ".yml",
        ".toml",
        ".ini",
        ".cfg",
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
    }

    def can_handle(self, path: Path) -> bool:
        return path.suffix.lower() in self.EXTENSIONS

    def extract(self, path: Path) -> str:
        return path.read_text(encoding="utf-8", errors="replace")


class PdfExtractor:
    """Extraktor für PDF-Dateien über PyMuPDF."""

    def can_handle(self, path: Path) -> bool:
        return path.suffix.lower() == ".pdf"

    def extract(self, path: Path) -> str:
        text_parts: list[str] = []
        with fitz.open(path) as doc:
            for page in doc:
                text_parts.append(page.get_text())
        return "\n".join(text_parts)


class DocxExtractor:
    """Extraktor für Word-Dokumente."""

    def can_handle(self, path: Path) -> bool:
        return path.suffix.lower() in {".docx", ".doc"}

    def extract(self, path: Path) -> str:
        doc = DocxDocument(str(path))
        return "\n".join(paragraph.text for paragraph in doc.paragraphs)


class CsvExtractor:
    """Extraktor für CSV-Dateien."""

    def can_handle(self, path: Path) -> bool:
        return path.suffix.lower() == ".csv"

    def extract(self, path: Path) -> str:
        rows: list[str] = []
        with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
            reader = csv.reader(f)
            for row in reader:
                rows.append(" | ".join(cell.strip() for cell in row if cell.strip()))
        return "\n".join(rows)


class ImageExtractor:
    """Extraktor für Bilder über OCR (Vision-Modell)."""

    EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}

    def can_handle(self, path: Path) -> bool:
        return path.suffix.lower() in self.EXTENSIONS

    def extract(self, path: Path) -> str:
        from kessel.vision import extract_text_from_image

        return extract_text_from_image(path)


# Reihenfolge ist wichtig: spezifische zuerst.
EXTRACTORS: list[TextExtractor] = [
    PdfExtractor(),
    DocxExtractor(),
    CsvExtractor(),
    ImageExtractor(),
    PlainTextExtractor(),
]


def extract_text(path: Path) -> str:
    """Extrahiert Text aus einer Datei."""
    if not path.is_file():
        raise FileNotFoundError(f"Datei nicht gefunden: {path}")

    for extractor in EXTRACTORS:
        if extractor.can_handle(path):
            return extractor.extract(path)

    supported = sorted({ext for ex in EXTRACTORS for ext in getattr(ex, "EXTENSIONS", {})})
    supported.extend([".pdf", ".docx", ".doc"])
    raise ValueError(
        f"Nicht unterstütztes Dateiformat: {path.suffix}. "
        f"Unterstützt werden: {', '.join(sorted(set(supported)))}"
    )


def normalize_text(text: str) -> str:
    """Bereinigt Text für die weitere Verarbeitung."""
    # Mehrfache Leerzeilen reduzieren
    text = re.sub(r"\n{3,}", "\n\n", text)
    # Führende/Ende-Leerzeichen pro Zeile und Gesamt
    text = "\n".join(line.strip() for line in text.splitlines())
    return text.strip()


def chunk_text(
    text: str,
    source: str,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> list[DocumentChunk]:
    """Zerlegt Text in überlappende Chunks.

    Strategie:
      1. Versuche, an Absatzgrenzen zu splitten.
      2. Falls Absätze zu lang sind, an Satzgrenzen.
      3. Falls nötig, an Wortgrenzen.
    """
    settings = get_settings()
    size = chunk_size if chunk_size is not None else settings.chunk_size
    overlap = chunk_overlap if chunk_overlap is not None else settings.chunk_overlap

    text = normalize_text(text)
    if not text:
        return []

    # Falls der ganze Text in einen Chunk passt, kurzschließen.
    if len(text) <= size:
        return [
            DocumentChunk(
                id=_chunk_id(source, 0, text),
                source=source,
                content=text,
                index=0,
            )
        ]

    separators = ["\n\n", ". ", "? ", "! ", "\n", " "]
    chunks: list[DocumentChunk] = []
    index = 0
    start = 0

    while start < len(text):
        end = min(start + size, len(text))

        if end < len(text):
            # Suche den besten Split-Punkt vor dem Ende.
            split_at = end
            for sep in separators:
                pos = text.rfind(sep, start + size // 2, end)
                if pos != -1:
                    split_at = pos + len(sep.rstrip())
                    break
            end = split_at

        chunk_text_str = text[start:end].strip()
        if chunk_text_str:
            chunks.append(
                DocumentChunk(
                    id=_chunk_id(source, index, chunk_text_str),
                    source=source,
                    content=chunk_text_str,
                    index=index,
                )
            )
            index += 1

        # Nächster Start mit Überlappung, aber nie rückwärts.
        step = max(1, end - start - overlap)
        start += step

    return chunks


_MAX_FILE_BYTES = 256 * 1024 * 1024  # 256 MB per file


def ingest_file(path: Path) -> list[DocumentChunk]:
    """Liest eine Datei und zerlegt sie in Chunks."""
    source = str(path.resolve())
    size = path.stat().st_size
    if size > _MAX_FILE_BYTES:
        raise ValueError(
            f"File too large ({size / 1024 / 1024:.1f} MB): {path.name}. "
            f"Maximum is {_MAX_FILE_BYTES / 1024 / 1024:.0f} MB."
        )
    if path.suffix.lower() == ".csv":
        return _chunk_csv(path, source=source)
    text = extract_text(path)
    return chunk_text(text, source=source)


def _chunk_csv(path: Path, source: str) -> list[DocumentChunk]:
    """Create one chunk per CSV row so each entry is independently retrievable."""
    chunks: list[DocumentChunk] = []
    with path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f)
        for index, row in enumerate(reader):
            content = " | ".join(cell.strip() for cell in row if cell.strip())
            if not content:
                continue
            chunks.append(
                DocumentChunk(
                    id=_chunk_id(source, index, content),
                    source=source,
                    content=content,
                    index=index,
                )
            )
    return chunks


def ingest_directory(directory: Path) -> list[DocumentChunk]:
    """Liest alle unterstützten Dateien in einem Verzeichnis rekursiv."""
    all_chunks: list[DocumentChunk] = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and any(ex.can_handle(path) for ex in EXTRACTORS):
            try:
                all_chunks.extend(ingest_file(path))
            except Exception as exc:
                # Fehlerhafte Dateien überspringen, aber melden.
                print(f"Warnung: konnte {path} nicht einlesen: {exc}")
    return all_chunks


def ingest_text(text: str, source: str = "cli") -> list[DocumentChunk]:
    """Verarbeitet beliebigen Rohtext."""
    return chunk_text(text, source=source)


def _chunk_id(source: str, index: int, content: str) -> str:
    """Erzeugt eine stabile Chunk-ID aus Quelle, Index und Inhalt."""
    from hashlib import sha256

    data = f"{source}:{index}:{content}".encode()
    return sha256(data).hexdigest()[:16]


_FORBIDDEN_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("224.0.0.0/4"),
    ipaddress.ip_network("240.0.0.0/4"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("ff00::/8"),
]

_URL_MAX_BYTES = 10 * 1024 * 1024


def _is_forbidden_ip(ip: str) -> bool:
    """True, wenn die IP zu Loopback/Private/Link-Local/Reserved/Multicast gehört."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return True
    return any(addr in network for network in _FORBIDDEN_NETWORKS)


def _resolve_ips(hostname: str) -> list[str]:
    """Löst einen Hostnamen in IPs auf."""
    try:
        return [str(info[4][0]) for info in socket.getaddrinfo(hostname, None)]
    except socket.gaierror:
        return []


def _is_safe_url(url: str) -> tuple[bool, str]:
    """Prüft, ob eine URL öffentlich erreichbar ist (kein SSRF)."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False, "Only http and https URLs are allowed."
    if not parsed.hostname:
        return False, "URL has no hostname."

    ips = _resolve_ips(parsed.hostname)
    if not ips:
        return False, f"Could not resolve hostname: {parsed.hostname}"
    for ip in ips:
        if _is_forbidden_ip(ip):
            return False, f"URL resolves to a forbidden address: {ip}"
    return True, ""


def fetch_url(url: str, timeout: int = 15, max_bytes: int = _URL_MAX_BYTES) -> str:
    """Holt den Textinhalt einer Webseite."""
    safe, reason = _is_safe_url(url)
    if not safe:
        raise ValueError(f"Unsafe URL: {reason}")

    try:
        response = requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": "Kessel/1.0"},
            stream=True,
            allow_redirects=True,
        )
        response.raise_for_status()
    except requests.RequestException as exc:
        raise ValueError(f"Konnte URL nicht laden: {url}. Fehler: {exc}") from exc

    # Auch alle Redirect-Ziele gegen private IPs prüfen.
    for resp in response.history + [response]:
        safe, reason = _is_safe_url(resp.url)
        if not safe:
            raise ValueError(f"Redirect led to unsafe URL: {reason}")

    content_type = (response.headers.get("Content-Type") or "").lower()
    if content_type and not (content_type.startswith("text/") or "html" in content_type):
        raise ValueError(f"Unsupported content type for URL: {content_type}")

    content_bytes = b""
    for chunk in response.iter_content(chunk_size=65536):
        content_bytes += chunk
        if len(content_bytes) > max_bytes:
            raise ValueError(f"URL content exceeds {max_bytes} bytes limit.")

    soup = BeautifulSoup(content_bytes, "html.parser")

    # Skripte, Styles und Navigations-Elemente entfernen.
    for element in soup(["script", "style", "nav", "footer", "header", "aside"]):
        element.decompose()

    # Titel extrahieren, falls vorhanden.
    title = ""
    if soup.title and soup.title.string:
        title = soup.title.string.strip()

    # Hauptinhalt bevorzugen.
    main = soup.find("main") or soup.find("article") or soup.find("body") or soup
    text = main.get_text(separator="\n", strip=True)

    if title:
        text = f"# {title}\n\n{text}"

    return normalize_text(text)


def is_url(text: str) -> bool:
    """Prüft, ob ein String wie eine URL aussieht."""
    parsed = urlparse(text)
    return bool(parsed.scheme in {"http", "https"} and parsed.netloc)


def ingest_url(url: str) -> list[DocumentChunk]:
    """Importiert eine Webseite in den Kessel."""
    text = fetch_url(url)
    return chunk_text(text, source=url)
