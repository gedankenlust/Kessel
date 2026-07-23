"""Strictly grounded chat over content stored in Kessel."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any, cast

import ollama

from kessel.chat_history import add_message, get_messages
from kessel.config import get_settings
from kessel.direct_lookup import direct_lookup
from kessel.embeddings import EmbeddingClient
from kessel.evidence import (
    EvidenceRef,
    display_source_name,
    evidence_marker,
    general_knowledge_marker,
    inventory_marker,
    no_evidence_marker,
    strip_markers,
)
from kessel.i18n import t
from kessel.models import DocumentChunk, SearchResult
from kessel.search import search
from kessel.store import DocumentStore

_MAX_LIST_CHUNKS = 80
_CITATION_RE = re.compile(r"\[(K[1-9][0-9]*)\]")
_LIST_QUERY_KEYWORDS = (
    "alle",
    "sämtliche",
    "vollständig",
    "komplett",
    "liste",
    "aufzählen",
    "list",
    "enumerate",
)
_INVENTORY_COMMANDS = {"/bestand", "/inventory", "/library"}
_INVENTORY_PATTERNS = (
    re.compile(
        r"\bwas\s+(?:hast\s+du|ist|liegt|befindet\s+sich)\s+(?:alles\s+)?"
        r"(?:im|in\s+(?:meinem|deinem))\s+kessel\b"
    ),
    re.compile(
        r"\bwelche\s+(?:dokumente|dateien|quellen|inhalte|eintr[aä]ge)\s+"
        r"(?:habe\s+ich|sind\s+(?:im|in\s+(?:meinem|deinem))\s+kessel)\b"
    ),
    re.compile(
        r"\bwas\s+habe\s+ich\s+(?:alles\s+)?"
        r"(?:gespeichert|hinzugef[uü]gt|abgelegt|importiert)\b"
    ),
    re.compile(
        r"\b(?:zeige|liste|nenne)\s+(?:mir\s+)?(?:meinen\s+)?"
        r"(?:bestand|bibliotheksinhalt|dokumente|dateien|quellen)\b"
    ),
    re.compile(
        r"\bwhat\s+(?:do\s+you\s+have|is|lies)\s+(?:all\s+)?"
        r"(?:in\s+(?:my|the)\s+kessel|in\s+the\s+pot)\b"
    ),
    re.compile(
        r"\bwhich\s+(?:documents|files|sources|items)\s+"
        r"(?:do\s+i\s+have|are\s+in\s+(?:my|the)\s+kessel)\b"
    ),
    re.compile(r"\bwhat\s+have\s+i\s+(?:saved|added|imported)\b"),
    re.compile(r"\b(?:show|list)\s+(?:my\s+)?(?:inventory|library|documents|files|sources)\b"),
)


class ChatError(Exception):
    """An error raised while generating or validating a chat response."""


def _system_prompt() -> str:
    return t("rag.system_prompt")


def _is_list_query(question: str) -> bool:
    """Use a cheap deterministic signal; grounding itself is verified separately."""
    words = set(re.findall(r"\b\w+\b", question.casefold()))
    return any(keyword in words for keyword in _LIST_QUERY_KEYWORDS)


def is_inventory_query(question: str) -> bool:
    """Recognize explicit library-inventory requests without using a model."""
    normalized = " ".join(question.casefold().strip().split())
    command = normalized.rstrip(".?!")
    if command in _INVENTORY_COMMANDS:
        return True
    return any(pattern.search(normalized) is not None for pattern in _INVENTORY_PATTERNS)


def _inventory_answer(store: DocumentStore) -> tuple[str, list[str]]:
    """Build a privacy-safe inventory directly from persisted metadata."""
    sources = store.list_sources()
    if not sources:
        return t("rag.inventory_empty"), []

    chunk_count = sum(store.count_source(source) for source in sources)
    summary_key = "rag.inventory_summary_one" if len(sources) == 1 else "rag.inventory_summary_many"
    lines = [
        t(summary_key, source_count=len(sources), chunk_count=chunk_count),
        "",
        *(f"- {display_source_name(source)}" for source in sources),
    ]
    topic_names = sorted(
        name
        for name in store.bucket_counts()
        if name.casefold() not in {"unknown", "unbekannt"}
    )
    if topic_names:
        lines.extend(("", t("rag.inventory_topics", topics=", ".join(topic_names))))
    return "\n".join(lines), sources


def _response_text(response: Any) -> str:
    try:
        return cast(str, response["message"]["content"]).strip()
    except (KeyError, TypeError) as exc:
        raise ValueError("Model response did not contain message content") from exc


def _json_response(response: Any) -> dict[str, Any]:
    raw = _response_text(response)
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("Model response was not valid JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("Model response JSON was not an object")
    return payload


def _candidate_chunks(
    question: str,
    results: list[SearchResult],
    store: DocumentStore,
) -> list[DocumentChunk]:
    """Return the chunks the answer is allowed to use."""
    if not results:
        return []
    if not _is_list_query(question):
        return [result.chunk for result in results]

    # A comprehensive query may need more than top-k chunks, but it must stay
    # confined to the most relevant source and within a bounded context size.
    source = results[0].chunk.source
    return store.get_source_chunks(source)[:_MAX_LIST_CHUNKS]


def _label_chunks(chunks: list[DocumentChunk]) -> tuple[str, dict[str, DocumentChunk]]:
    labels: dict[str, DocumentChunk] = {}
    parts: list[str] = []
    for position, chunk in enumerate(chunks, start=1):
        label = f"K{position}"
        labels[label] = chunk
        content = chunk.content.replace("\n", " ").strip()
        source = display_source_name(chunk.source)
        parts.append(f"[{label}] Source: {source}; section: {chunk.index + 1}\n{content}")
    return "\n\n---\n\n".join(parts), labels


def _cited_context(labels: dict[str, DocumentChunk], citations: set[str]) -> str:
    """Format only the chunks that the candidate answer actually cited."""
    parts: list[str] = []
    for label in sorted(citations, key=lambda value: int(value[1:])):
        chunk = labels[label]
        content = chunk.content.replace("\n", " ").strip()
        source = display_source_name(chunk.source)
        parts.append(f"[{label}] Source: {source}; section: {chunk.index + 1}\n{content}")
    return "\n\n---\n\n".join(parts)


def _history_messages(session_id: str) -> list[dict[str, str]]:
    history: list[dict[str, str]] = []
    for message in get_messages(session_id, limit=10):
        history.append(
            {
                "role": message["role"],
                "content": strip_markers(message["content"]),
            }
        )
    return history


def _generate_candidate(
    *,
    client: ollama.Client,
    model: str,
    question: str,
    context: str,
    system_prompt: str,
    history: list[dict[str, str]],
) -> tuple[str, set[str]]:
    prompt = t("rag.grounded_prompt", context=context, question=question)
    messages = [{"role": "system", "content": system_prompt}, *history]
    messages.append({"role": "user", "content": prompt})
    response = client.chat(
        model=model,
        messages=messages,
        format="json",
        options={"temperature": 0},
    )
    payload = _json_response(response)
    answer = payload.get("answer")
    citations = payload.get("citations")
    if not isinstance(answer, str) or not isinstance(citations, list):
        return "", set()
    declared = {citation for citation in citations if isinstance(citation, str)}
    inline = set(_CITATION_RE.findall(answer))
    if not answer.strip() or not declared or declared != inline:
        return "", set()
    return answer.strip(), declared


def _verify_candidate(
    *,
    client: ollama.Client,
    model: str,
    question: str,
    answer: str,
    context: str,
    citations: set[str],
) -> set[str]:
    """Use a separate, context-only pass to reject unsupported answers."""
    prompt = t(
        "rag.verify_prompt",
        question=question,
        answer=answer,
        context=context,
        citations=", ".join(sorted(citations)),
    )
    response = client.chat(
        model=model,
        messages=[
            {"role": "system", "content": t("rag.verify_system_prompt")},
            {"role": "user", "content": prompt},
        ],
        format="json",
        options={"temperature": 0},
    )
    payload = _json_response(response)
    if payload.get("supported") is not True:
        return set()
    verified = payload.get("citations")
    if not isinstance(verified, list):
        return set()
    verified_ids = {citation for citation in verified if isinstance(citation, str)}
    return citations if citations.issubset(verified_ids) else set()


def _strict_no_evidence(question: str) -> str:
    return f"{t('rag.no_results')}\n\n{no_evidence_marker(question)}"


def _has_query_anchor(question: str, chunks: list[DocumentChunk]) -> bool:
    """Detect literal evidence that distinguishes a failed check from no match."""
    stop_words = {
        "aber",
        "aus",
        "das",
        "dem",
        "den",
        "der",
        "die",
        "du",
        "ein",
        "eine",
        "für",
        "habe",
        "ich",
        "im",
        "in",
        "ist",
        "kessel",
        "mir",
        "the",
        "was",
        "what",
        "wie",
        "you",
    }
    terms = {
        word
        for word in re.findall(r"\b\w+\b", question.casefold())
        if len(word) >= 4 and word not in stop_words
    }
    if not terms:
        return False
    searchable = " ".join(
        f"{chunk.content} {display_source_name(chunk.source)}".casefold() for chunk in chunks
    )
    return any(term in searchable for term in terms)


class ChatStream:
    """Generate, verify, and then emit a grounded answer.

    The UI keeps the familiar iterator API, but unverified model output is never
    streamed to screen. Only the final verified answer (or a refusal) is emitted.
    """

    def __init__(
        self,
        question: str,
        store: DocumentStore | None = None,
        embedder: EmbeddingClient | None = None,
        top_k: int | None = None,
        system_prompt: str | None = None,
        session_id: str = "default",
        include_history: bool = True,
    ) -> None:
        self.question = question
        self._store = store
        self._embedder = embedder
        self._top_k = top_k
        self._system_prompt = system_prompt
        self._session_id = session_id
        self._include_history = include_history
        self.sources: list[str] = []
        self.evidence: list[EvidenceRef] = []
        self.full_answer = ""

    def _finish(self, stored_answer: str, visible_answer: str) -> Iterator[str]:
        self.full_answer = stored_answer
        add_message("user", self.question, session_id=self._session_id)
        add_message("assistant", stored_answer, session_id=self._session_id)
        yield visible_answer

    def __iter__(self) -> Iterator[str]:
        store = self._store or DocumentStore()
        if is_inventory_query(self.question):
            answer, self.sources = _inventory_answer(store)
            stored_answer = f"{answer}\n\n{inventory_marker()}"
            yield from self._finish(stored_answer, answer)
            return

        lookup = direct_lookup(self.question, store)
        if lookup.handled:
            if lookup.result is None:
                refused = _strict_no_evidence(self.question)
                yield from self._finish(refused, t("rag.no_results"))
                return
            self.evidence = lookup.result.evidence
            self.sources = lookup.result.sources
            markers = " ".join(evidence_marker(ref) for ref in self.evidence)
            stored_answer = f"{lookup.result.answer}\n\n{markers}"
            yield from self._finish(stored_answer, lookup.result.answer)
            return

        settings = get_settings()
        embedder = self._embedder or EmbeddingClient()
        results = search(
            query=self.question,
            store=store,
            embedder=embedder,
            top_k=self._top_k,
        )
        chunks = _candidate_chunks(self.question, results, store)
        if not chunks:
            answer = _strict_no_evidence(self.question)
            yield from self._finish(answer, t("rag.no_results"))
            return

        context, labels = _label_chunks(chunks)
        history = _history_messages(self._session_id) if self._include_history else []
        client = ollama.Client(host=settings.ollama_url)
        answer = ""
        citations: set[str] = set()
        try:
            answer, citations = _generate_candidate(
                client=client,
                model=settings.chat_model,
                question=self.question,
                context=context,
                system_prompt=self._system_prompt or _system_prompt(),
                history=history,
            )
            if not citations or not citations.issubset(labels):
                answer = ""
            if answer:
                citations = _verify_candidate(
                    client=client,
                    model=settings.chat_model,
                    question=self.question,
                    answer=answer,
                    context=_cited_context(labels, citations),
                    citations=citations,
                )
        except ValueError:
            answer = ""
            citations = set()
        except Exception as exc:
            raise ChatError(
                t("rag.chat_error", model=settings.chat_model, error=str(exc))
            ) from exc

        if not answer or not citations:
            if _has_query_anchor(self.question, chunks):
                failed = t("rag.validation_failed")
                yield from self._finish(failed, failed)
            else:
                refused = _strict_no_evidence(self.question)
                yield from self._finish(refused, t("rag.no_results"))
            return

        ordered_citations = sorted(citations, key=lambda value: int(value[1:]))
        self.evidence = [
            EvidenceRef(
                source=labels[label].source,
                index=labels[label].index,
                chunk_id=labels[label].id,
            )
            for label in ordered_citations
        ]
        self.sources = sorted({ref.source for ref in self.evidence})
        markers = " ".join(evidence_marker(ref) for ref in self.evidence)
        stored_answer = f"{answer}\n\n{markers}"
        yield from self._finish(stored_answer, answer)


def chat_stream(
    question: str,
    store: DocumentStore | None = None,
    embedder: EmbeddingClient | None = None,
    top_k: int | None = None,
    system_prompt: str | None = None,
    session_id: str = "default",
    include_history: bool = True,
) -> ChatStream:
    """Return an iterator that exposes only a verified grounded answer."""
    return ChatStream(
        question=question,
        store=store,
        embedder=embedder,
        top_k=top_k,
        system_prompt=system_prompt,
        session_id=session_id,
        include_history=include_history,
    )


def chat(
    question: str,
    store: DocumentStore | None = None,
    embedder: EmbeddingClient | None = None,
    top_k: int | None = None,
    system_prompt: str | None = None,
    session_id: str = "default",
    include_history: bool = True,
) -> str:
    """Answer from Kessel sources or return a deterministic refusal."""
    streamer = chat_stream(
        question=question,
        store=store,
        embedder=embedder,
        top_k=top_k,
        system_prompt=system_prompt,
        session_id=session_id,
        include_history=include_history,
    )
    list(streamer)
    return streamer.full_answer


def general_chat(question: str, session_id: str = "default") -> str:
    """Answer from model knowledge only after explicit user opt-in."""
    settings = get_settings()
    client = ollama.Client(host=settings.ollama_url)
    try:
        response = client.chat(
            model=settings.chat_model,
            messages=[
                {"role": "system", "content": t("rag.general_system_prompt")},
                {"role": "user", "content": question},
            ],
        )
        answer = _response_text(response)
    except Exception as exc:
        raise ChatError(t("rag.chat_error", model=settings.chat_model, error=str(exc))) from exc
    stored_answer = f"{answer}\n\n{general_knowledge_marker()}"
    add_message("assistant", stored_answer, session_id=session_id)
    return stored_answer
