"""Deterministic source lookups for quotes and explicit passage questions."""

from __future__ import annotations

import re
from dataclasses import dataclass

from kessel.evidence import EvidenceRef, display_source_name
from kessel.i18n import t
from kessel.models import DocumentChunk
from kessel.store import DocumentStore

_CONTINUATION_RE = re.compile(
    r"(?:\.{2,}|…+|\s[-–—]\s)?\s*"
    r"(?:wie\s+(?:geht\s+(?:es\s+)?weiter|lautet\s+die\s+fortsetzung)|"
    r"(?:bitte\s+)?(?:fortsetzen|weiterzitieren)|"
    r"how\s+does\s+it\s+continue|continue\s+(?:the\s+)?quote)\s*[?!.]*$",
    flags=re.IGNORECASE,
)
_PASSAGE_PATTERNS = (
    re.compile(
        r"^\s*was\s+steht\s+(?:alles\s+)?(?:über|zu)\s+(.+?)"
        r"(?:\s+(?:im|in\s+(?:meinem|deinem))\s+kessel)?\s*[?!.]*$",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:zeige|finde)\s+(?:mir\s+)?(?:die\s+)?(?:stelle|stellen|passage|passagen)"
        r"\s+(?:über|zu|mit)\s+(.+?)\s*[?!.]*$",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"^\s*what\s+(?:is\s+written|do\s+my\s+sources\s+say)\s+about\s+(.+?)"
        r"(?:\s+in\s+(?:my|the)\s+kessel)?\s*[?!.]*$",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"^\s*(?:show|find)\s+(?:me\s+)?(?:the\s+)?(?:passage|passages)"
        r"\s+(?:about|with)\s+(.+?)\s*[?!.]*$",
        flags=re.IGNORECASE,
    ),
)
_STOP_WORDS = {
    "der",
    "die",
    "das",
    "den",
    "dem",
    "des",
    "ein",
    "eine",
    "einen",
    "einem",
    "einer",
    "und",
    "oder",
    "von",
    "im",
    "in",
    "zu",
    "über",
    "the",
    "a",
    "an",
    "and",
    "or",
    "of",
    "about",
}
_MAX_DIRECT_MATCHES = 5
_MAX_EXCERPT_CHARS = 760


@dataclass(frozen=True)
class DirectAnswer:
    """A response copied directly from stored chunks without model generation."""

    answer: str
    evidence: list[EvidenceRef]

    @property
    def sources(self) -> list[str]:
        return sorted({ref.source for ref in self.evidence})


@dataclass(frozen=True)
class DirectLookup:
    """Whether a question belongs to a deterministic lookup route."""

    handled: bool
    result: DirectAnswer | None = None


@dataclass(frozen=True)
class _MergedSource:
    text: str
    chunks: list[tuple[DocumentChunk, int, int]]


def _normalized_with_map(text: str) -> tuple[str, list[int]]:
    """Normalize punctuation/whitespace while retaining original positions."""
    normalized: list[str] = []
    positions: list[int] = []
    for index, char in enumerate(text):
        folded = char.casefold()
        if any(part.isalnum() for part in folded):
            for part in folded:
                if part.isalnum():
                    normalized.append(part)
                    positions.append(index)
        elif normalized and normalized[-1] != " ":
            normalized.append(" ")
            positions.append(index)
    while normalized and normalized[-1] == " ":
        normalized.pop()
        positions.pop()
    return "".join(normalized), positions


def _normalized(text: str) -> str:
    return _normalized_with_map(text)[0]


def _merge_chunks(chunks: list[DocumentChunk]) -> _MergedSource:
    ordered = sorted(chunks, key=lambda chunk: chunk.index)
    if not ordered:
        return _MergedSource(text="", chunks=[])

    text = ordered[0].content
    spans: list[tuple[DocumentChunk, int, int]] = [(ordered[0], 0, len(text))]
    for chunk in ordered[1:]:
        overlap = 0
        max_overlap = min(len(text), len(chunk.content), 1024)
        for size in range(max_overlap, 0, -1):
            if text[-size:] == chunk.content[:size]:
                overlap = size
                break
        if overlap:
            start = len(text) - overlap
            text += chunk.content[overlap:]
        else:
            separator = "\n\n"
            start = len(text) + len(separator)
            text += separator + chunk.content
        spans.append((chunk, start, start + len(chunk.content)))
    return _MergedSource(text=text, chunks=spans)


def _source_evidence(
    merged: _MergedSource,
    start: int,
    end: int,
) -> list[EvidenceRef]:
    refs: list[EvidenceRef] = []
    for chunk, chunk_start, chunk_end in merged.chunks:
        if chunk_end <= start or chunk_start >= end:
            continue
        refs.append(EvidenceRef(source=chunk.source, index=chunk.index, chunk_id=chunk.id))
    return refs or [
        EvidenceRef(
            source=merged.chunks[0][0].source,
            index=merged.chunks[0][0].index,
            chunk_id=merged.chunks[0][0].id,
        )
    ]


def _bounded_passage(text: str, start: int, max_chars: int = _MAX_EXCERPT_CHARS) -> str:
    """Return a readable passage without cutting mid-sentence when possible."""
    remaining = text[start:].strip()
    if len(remaining) <= max_chars:
        return remaining
    candidate = remaining[:max_chars]
    boundaries = [candidate.rfind(mark) for mark in (". ", "? ", "! ", "\n")]
    boundary = max(boundaries)
    if boundary >= max_chars // 2:
        candidate = candidate[: boundary + 1]
    return candidate.rstrip() + " …"


def _passage_around(text: str, center: int) -> str:
    """Return a passage centered on a literal match and aligned to sentences."""
    lower_bound = max(0, center - 180)
    preceding = text[lower_bound:center]
    boundaries = [preceding.rfind(mark) for mark in (". ", "? ", "! ", "\n")]
    boundary = max(boundaries)
    start = lower_bound + boundary + 2 if boundary >= 0 else lower_bound
    if start > 0 and start < len(text) and text[start - 1].isalnum():
        next_space = text.find(" ", start)
        if 0 <= next_space < center:
            start = next_space + 1
    return _bounded_passage(text, start)


def _quote_prefix(question: str) -> str | None:
    cue = _CONTINUATION_RE.search(question)
    if cue is None:
        return None
    prefix = question[: cue.start()].strip(" \t\n\r\"'„“‚‘.,;:!?…-–—")
    return prefix if len(_normalized(prefix)) >= 20 else None


def _passage_topic(question: str) -> str | None:
    for pattern in _PASSAGE_PATTERNS:
        match = pattern.match(question)
        if match is None:
            continue
        topic = re.sub(
            r"\s+(?:im|in\s+(?:meinem|deinem)|in\s+(?:my|the))\s+kessel\s*$",
            "",
            match.group(1),
            flags=re.IGNORECASE,
        ).strip(" \t\n\r\"'„“‚‘.,;:!?…")
        if topic:
            return topic
    return None


def _find_quote_continuation(prefix: str, store: DocumentStore) -> DirectAnswer | None:
    normalized_prefix = _normalized(prefix)
    for source in store.list_sources():
        merged = _merge_chunks(store.get_source_chunks(source))
        normalized_text, positions = _normalized_with_map(merged.text)
        match_start = normalized_text.find(normalized_prefix)
        if match_start < 0:
            continue
        original_start = positions[match_start]
        passage = _bounded_passage(merged.text, original_start)
        quoted_passage = passage.replace("\n", "\n> ")
        passage_end = min(len(merged.text), original_start + len(passage))
        evidence = _source_evidence(merged, original_start, passage_end)
        citations = " ".join(f"[K{position}]" for position in range(1, len(evidence) + 1))
        answer = t(
            "rag.direct_continuation",
            source=display_source_name(source),
            passage=quoted_passage,
            citations=citations,
        )
        return DirectAnswer(answer=answer, evidence=evidence)
    return None


def _topic_terms(topic: str) -> list[str]:
    return [
        word
        for word in _normalized(topic).split()
        if len(word) >= 3 and word not in _STOP_WORDS
    ]


def _chunk_topic_match(chunk: DocumentChunk, topic: str, terms: list[str]) -> int | None:
    normalized_content, positions_map = _normalized_with_map(chunk.content)
    normalized_topic = _normalized(topic)
    phrase_position = normalized_content.find(normalized_topic)
    if phrase_position >= 0:
        return positions_map[phrase_position]
    if not terms:
        return None
    positions = [normalized_content.find(term) for term in terms]
    return positions_map[min(positions)] if all(position >= 0 for position in positions) else None


def _find_topic_passages(topic: str, store: DocumentStore) -> DirectAnswer | None:
    terms = _topic_terms(topic)
    matches: list[tuple[DocumentChunk, int]] = []
    for source in store.list_sources():
        for chunk in store.get_source_chunks(source):
            match_position = _chunk_topic_match(chunk, topic, terms)
            if match_position is not None:
                matches.append((chunk, match_position))
                if len(matches) >= _MAX_DIRECT_MATCHES:
                    break
        if len(matches) >= _MAX_DIRECT_MATCHES:
            break
    if not matches:
        return None

    evidence = [
        EvidenceRef(source=chunk.source, index=chunk.index, chunk_id=chunk.id)
        for chunk, _match_position in matches
    ]
    parts = [t("rag.direct_matches", topic=topic)]
    for position, (chunk, match_position) in enumerate(matches, start=1):
        passage = _passage_around(chunk.content, match_position)
        quoted_passage = passage.replace("\n", "\n> ")
        parts.append(
            t(
                "rag.direct_match",
                source=display_source_name(chunk.source),
                passage=quoted_passage,
                citation=f"K{position}",
            )
        )
    return DirectAnswer(answer="\n\n".join(parts), evidence=evidence)


def direct_lookup(question: str, store: DocumentStore) -> DirectLookup:
    """Handle exact quote continuations and explicit passage requests."""
    prefix = _quote_prefix(question)
    if prefix is not None:
        return DirectLookup(handled=True, result=_find_quote_continuation(prefix, store))

    topic = _passage_topic(question)
    if topic is not None:
        return DirectLookup(handled=True, result=_find_topic_passages(topic, store))

    return DirectLookup(handled=False)
