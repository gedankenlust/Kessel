"""Strictly grounded chat over content stored in Kessel."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Iterator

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
from kessel.llm import Cancelled, ask
from kessel.models import DocumentChunk
from kessel.search import search
from kessel.search_index import query_terms
from kessel.stopwords import STOPWORDS
from kessel.store import DocumentStore

_MAX_LIST_CHUNKS = 80
_LIST_HITS = 40
# Hits far below the best one only distract from the entries that belong on a list.
_MIN_LIST_RELEVANCE = 0.35
_ORIGINAL_HITS = 3
_REWRITE_MESSAGES = 4
_REWRITE_CHARS = 600
_REWRITE_TOKENS = 120
_HISTORY_MESSAGES = 10
_NO_ANSWER = "NO_ANSWER"
_VERDICT_SCHEMA = {
    "type": "object",
    "properties": {"supported": {"type": "boolean"}},
    "required": ["supported"],
}
_CITATION_RE = re.compile(r"\[(K[1-9][0-9]*)\]")
_CITATION_GROUP_RE = re.compile(r"\[\s*(K\d+(?:\s*[,;]\s*K\d+)*)\s*\]")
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
    counts = store.source_counts()
    if not counts:
        return t("rag.inventory_empty"), []
    sources = list(counts)
    chunk_count = sum(counts.values())
    summary_key = "rag.inventory_summary_one" if len(sources) == 1 else "rag.inventory_summary_many"
    lines = [
        t(summary_key, source_count=len(sources), chunk_count=chunk_count),
        "",
        *(f"- {display_source_name(source)}" for source in sources),
    ]
    topic_names = sorted(
        name for name in store.bucket_counts() if name.casefold() not in {"unknown", "unbekannt"}
    )
    if topic_names:
        lines.extend(("", t("rag.inventory_topics", topics=", ".join(topic_names))))
    return "\n".join(lines), sources


def _candidate_chunks(
    question: str,
    completed: str,
    store: DocumentStore,
    embedder: EmbeddingClient,
    top_k: int | None,
) -> list[DocumentChunk]:
    """Return the chunks the answer is allowed to use.

    ``completed`` is the question with everything it refers to. The original wording adds a
    few hits of its own, in case the model completed the question wrongly.
    """
    if not _is_list_query(question):
        results = search(completed, store, embedder, top_k=top_k)
        if completed != question:
            results += search(question, store, embedder, top_k=_ORIGINAL_HITS)
        return list({result.chunk.id: result.chunk for result in results}.values())

    # The entries of a list may be spread over many documents or fill a single long one, so
    # it gets the matching sections of all documents and the best document as a whole.
    results = search(completed, store, embedder, top_k=max(top_k or 0, _LIST_HITS))
    if not results:
        return []
    limit = results[0].score * _MIN_LIST_RELEVANCE
    hits = [result.chunk for result in results if result.score >= limit]
    chunks = {chunk.id: chunk for chunk in hits}
    for chunk in store.get_source_chunks(hits[0].source)[: _MAX_LIST_CHUNKS - len(chunks)]:
        chunks.setdefault(chunk.id, chunk)
    order = {source: rank for rank, source in enumerate(dict.fromkeys(c.source for c in hits))}
    return sorted(chunks.values(), key=lambda chunk: (order[chunk.source], chunk.index))


def _complete_question(
    question: str, history: list[dict[str, str]], is_cancelled: Callable[[], bool] | None = None
) -> str:
    """Complete a follow-up such as "And what does it cost?" with what it refers to."""
    recent = history[-_REWRITE_MESSAGES:]
    if not recent:
        return question
    conversation = "\n".join(
        f"{message['role']}: {message['content'][:_REWRITE_CHARS]}" for message in recent
    )
    prompt = t("rag.rewrite_prompt", conversation=conversation, question=question)
    answer = ask(
        get_settings().chat_model,
        [{"role": "user", "content": prompt}],
        max_tokens=_REWRITE_TOKENS,
        is_cancelled=is_cancelled,
    )
    return " ".join(answer.split()) or question


def _format_chunk(label: str, chunk: DocumentChunk) -> str:
    # Line breaks stay intact: they separate table rows and list items.
    source = display_source_name(chunk.source)
    return f"[{label}] Source: {source}; section: {chunk.index + 1}\n{chunk.content.strip()}"


def _format_context(labels: dict[str, DocumentChunk]) -> str:
    return "\n\n---\n\n".join(_format_chunk(label, chunk) for label, chunk in labels.items())


def _history_messages(session_id: str) -> list[dict[str, str]]:
    return [
        {
            "role": message["role"],
            "content": _CITATION_RE.sub("", strip_markers(message["content"])),
        }
        for message in get_messages(session_id, limit=_HISTORY_MESSAGES)
    ]


def _normalize_citations(answer: str) -> str:
    """Rewrite variants such as "[K1, K2]" to "[K1] [K2]"."""
    return _CITATION_GROUP_RE.sub(
        lambda match: " ".join(f"[{label}]" for label in re.findall(r"K\d+", match.group(1))),
        answer,
    )


def _generate_candidate(
    question: str,
    context: str,
    system_prompt: str,
    history: list[dict[str, str]],
    is_cancelled: Callable[[], bool] | None = None,
) -> str:
    """Return a cited answer, or an empty string if the model found none.

    Plain text instead of JSON, because quotation marks inside an answer would end the
    JSON string early and cut the answer off.
    """
    prompt = t("rag.grounded_prompt", context=context, question=question)
    answer = ask(
        get_settings().chat_model,
        [
            {"role": "system", "content": system_prompt},
            *history,
            {"role": "user", "content": prompt},
        ],
        is_cancelled=is_cancelled,
    )
    return "" if _NO_ANSWER in answer else _normalize_citations(answer)


def _is_supported(
    question: str, answer: str, context: str, is_cancelled: Callable[[], bool] | None = None
) -> bool:
    """Use a separate, context-only pass to reject unsupported answers."""
    prompt = t("rag.verify_prompt", question=question, answer=answer, context=context)
    verdict = ask(
        get_settings().chat_model,
        [
            {"role": "system", "content": t("rag.verify_system_prompt")},
            {"role": "user", "content": prompt},
        ],
        schema=_VERDICT_SCHEMA,
        is_cancelled=is_cancelled,
    )
    try:
        return json.loads(verdict).get("supported") is True
    except (json.JSONDecodeError, AttributeError):
        return False


def _strict_no_evidence(question: str) -> str:
    return f"{t('rag.no_results')}\n\n{no_evidence_marker(question)}"


def _has_query_anchor(question: str, chunks: list[DocumentChunk]) -> bool:
    """Detect literal evidence that distinguishes a failed check from no match."""
    searchable = " ".join(
        f"{chunk.content} {display_source_name(chunk.source)}".casefold() for chunk in chunks
    )
    return any(
        term in searchable
        for term in query_terms(question)
        if len(term) >= 4 and term not in STOPWORDS
    )


def _chat_error(exc: Exception) -> ChatError:
    return ChatError(t("rag.chat_error", model=get_settings().chat_model, error=exc))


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
        on_step: Callable[[str], None] | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> None:
        self._on_step = on_step
        self._is_cancelled = is_cancelled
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

    def _step(self, name: str) -> None:
        """Announce the next step ("search", "answer" or "check") unless the user stopped."""
        if self._is_cancelled is not None and self._is_cancelled():
            raise Cancelled
        if self._on_step is not None:
            self._on_step(name)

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

        history = _history_messages(self._session_id) if self._include_history else []
        self._step("search")
        try:
            completed = _complete_question(self.question, history, self._is_cancelled)
        except Cancelled:
            raise
        except Exception as exc:
            raise _chat_error(exc) from exc
        embedder = self._embedder or EmbeddingClient()
        chunks = _candidate_chunks(self.question, completed, store, embedder, self._top_k)
        if not chunks:
            answer = _strict_no_evidence(self.question)
            yield from self._finish(answer, t("rag.no_results"))
            return

        labels = {f"K{position}": chunk for position, chunk in enumerate(chunks, start=1)}
        question = self.question
        if completed != question:
            question = f"{question}\n({completed})"
        self._step("answer")
        try:
            answer = _generate_candidate(
                question,
                _format_context(labels),
                self._system_prompt or t("rag.system_prompt"),
                history,
                self._is_cancelled,
            )
            citations = set(_CITATION_RE.findall(answer))
            cited = {label: chunk for label, chunk in labels.items() if label in citations}
            rejected = bool(answer) and not (citations and len(cited) == len(citations))
            if answer and not rejected:
                self._step("check")
                rejected = not _is_supported(
                    question, answer, _format_context(cited), self._is_cancelled
                )
        except Cancelled:
            raise
        except Exception as exc:
            raise _chat_error(exc) from exc

        if not answer or rejected:
            # "Could not verify" is only honest if the sources do touch the question.
            if rejected and _has_query_anchor(self.question, chunks):
                failed = t("rag.validation_failed")
                yield from self._finish(failed, failed)
            else:
                refused = _strict_no_evidence(self.question)
                yield from self._finish(refused, t("rag.no_results"))
            return

        # Number the citations consecutively, so [K1] always means the first listed source.
        numbers = {label: f"[K{position}]" for position, label in enumerate(cited, start=1)}
        answer = _CITATION_RE.sub(lambda match: numbers[match.group(1)], answer)
        self.evidence = [
            EvidenceRef(source=chunk.source, index=chunk.index, chunk_id=chunk.id)
            for chunk in cited.values()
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
    on_step: Callable[[str], None] | None = None,
    is_cancelled: Callable[[], bool] | None = None,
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
        on_step=on_step,
        is_cancelled=is_cancelled,
    )


def general_chat(
    question: str, session_id: str = "default", is_cancelled: Callable[[], bool] | None = None
) -> str:
    """Answer from model knowledge only after explicit user opt-in."""
    try:
        answer = ask(
            get_settings().chat_model,
            [
                {"role": "system", "content": t("rag.general_system_prompt")},
                {"role": "user", "content": question},
            ],
            temperature=0.7,
            is_cancelled=is_cancelled,
        )
    except Cancelled:
        raise
    except Exception as exc:
        raise _chat_error(exc) from exc
    stored_answer = f"{answer}\n\n{general_knowledge_marker()}"
    add_message("assistant", stored_answer, session_id=session_id)
    return stored_answer
