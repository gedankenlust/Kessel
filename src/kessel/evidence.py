"""Machine-readable evidence markers used by RAG answers and the desktop UI."""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

_EVIDENCE_RE = re.compile(r"\[Kessel-Evidence:([A-Za-z0-9_-]+)\]")
_NO_EVIDENCE_RE = re.compile(r"\[Kessel-No-Evidence:([A-Za-z0-9_-]+)\]")
_GENERAL_RE = re.compile(r"\[Kessel-General-Knowledge\]")
_INVENTORY_RE = re.compile(r"\[Kessel-Inventory\]")
_LEGACY_SOURCE_RE = re.compile(r"\[?(?:Quelle|Source):\s*([^\]\n,]+)\]?", flags=re.IGNORECASE)


@dataclass(frozen=True)
class EvidenceRef:
    """A verified source chunk attached to a grounded answer."""

    source: str
    index: int
    chunk_id: str


def _encode(payload: dict[str, object]) -> str:
    raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode(value: str) -> dict[str, object] | None:
    try:
        padded = value + "=" * (-len(value) % 4)
        decoded = base64.urlsafe_b64decode(padded).decode("utf-8")
        payload = json.loads(decoded)
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def evidence_marker(ref: EvidenceRef) -> str:
    """Serialize an evidence reference without exposing it as visible chat copy."""
    return (
        "[Kessel-Evidence:"
        + _encode({"source": ref.source, "index": ref.index, "chunk_id": ref.chunk_id})
        + "]"
    )


def no_evidence_marker(question: str) -> str:
    """Mark a refusal so the UI can offer an explicit general-knowledge fallback."""
    return f"[Kessel-No-Evidence:{_encode({'question': question})}]"


def general_knowledge_marker() -> str:
    """Mark a response that deliberately does not use the user's sources."""
    return "[Kessel-General-Knowledge]"


def inventory_marker() -> str:
    """Mark an answer assembled directly from the local document store."""
    return "[Kessel-Inventory]"


def parse_evidence(text: str) -> list[EvidenceRef]:
    """Parse unique evidence references from a stored answer."""
    refs: list[EvidenceRef] = []
    seen: set[tuple[str, int, str]] = set()
    for match in _EVIDENCE_RE.finditer(text):
        payload = _decode(match.group(1))
        if payload is None:
            continue
        source = payload.get("source")
        index = payload.get("index")
        chunk_id = payload.get("chunk_id")
        if (
            not isinstance(source, str)
            or not isinstance(index, int)
            or not isinstance(chunk_id, str)
        ):
            continue
        key = (source, index, chunk_id)
        if key not in seen:
            seen.add(key)
            refs.append(EvidenceRef(source=source, index=index, chunk_id=chunk_id))
    return refs


def parse_no_evidence_question(text: str) -> str | None:
    """Return the question encoded in a strict no-evidence response."""
    match = _NO_EVIDENCE_RE.search(text)
    if match is None:
        return None
    payload = _decode(match.group(1))
    question = payload.get("question") if payload else None
    return question if isinstance(question, str) else None


def is_general_knowledge(text: str) -> bool:
    """Return whether a response was explicitly generated without Kessel sources."""
    return _GENERAL_RE.search(text) is not None


def is_inventory_response(text: str) -> bool:
    """Return whether the answer was assembled directly from library metadata."""
    return _INVENTORY_RE.search(text) is not None


def legacy_sources(text: str) -> list[str]:
    """Read citations stored by older Kessel versions."""
    return [match.strip() for match in _LEGACY_SOURCE_RE.findall(text) if match.strip()]


def strip_markers(text: str) -> str:
    """Remove internal and legacy citation markers from visible answer text."""
    text = _EVIDENCE_RE.sub("", text)
    text = _NO_EVIDENCE_RE.sub("", text)
    text = _GENERAL_RE.sub("", text)
    text = _INVENTORY_RE.sub("", text)
    text = _LEGACY_SOURCE_RE.sub("", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def source_title(source: str) -> str:
    """Return the words of a file name or web address, as far as they describe the content."""
    parsed = urlparse(source)
    if parsed.scheme in {"http", "https"}:
        name = unquote(parsed.path)
    else:
        name = Path(source).stem if parsed.scheme != "note" else Path(source).name
    return " ".join(re.findall(r"[^\W_]+", name))


def display_source_name(source: str) -> str:
    """Return a privacy-safe source label without a local path."""
    parsed = urlparse(source)
    if parsed.scheme in {"http", "https"}:
        name = unquote(Path(parsed.path).name)
        return f"{parsed.netloc} / {name}" if name else parsed.netloc
    name = Path(source).name
    return name or source
