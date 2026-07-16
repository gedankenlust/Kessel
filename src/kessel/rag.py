"""RAG-Chat über den Kessel-Inhalt."""

from __future__ import annotations

from collections.abc import Iterator
from typing import cast

import ollama

from kessel.chat_history import add_message, get_messages
from kessel.config import get_settings
from kessel.embeddings import EmbeddingClient
from kessel.i18n import t
from kessel.search import search
from kessel.store import DocumentStore


def _system_prompt() -> str:
    return t("rag.system_prompt")


_MAX_LIST_CHUNKS = 500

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


def _is_list_query(question: str) -> bool:
    import ollama

    from kessel.config import get_settings

    settings = get_settings()
    prompt = (
        "Respond with exactly 'YES' if the user is asking for a comprehensive list, "
        "enumeration, or all items of a certain kind. Otherwise respond with 'NO'.\n"
        f"Question: {question}"
    )
    try:
        client = ollama.Client(host=settings.ollama_url)
        response = client.chat(
            model=settings.chat_model,
            messages=[{"role": "user", "content": prompt}],
        )
        answer = str(response["message"]["content"]).strip().upper()
        return "YES" in answer
    except Exception:
        lowered = question.lower()
        return any(kw in lowered for kw in _LIST_QUERY_KEYWORDS)


class ChatError(Exception):
    """Fehler während des RAG-Chats."""

    pass


class ChatStream:
    """Streams a chat answer token by token and stores the final message."""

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
        self.full_answer: str = ""

    def __iter__(self) -> Iterator[str]:
        settings = get_settings()
        store = self._store or DocumentStore()
        embedder = self._embedder or EmbeddingClient()

        results = search(
            query=self.question,
            store=store,
            embedder=embedder,
            top_k=self._top_k,
        )

        if not results:
            answer = t("rag.no_results")
            self.full_answer = answer
            add_message("user", self.question, session_id=self._session_id)
            add_message("assistant", answer, session_id=self._session_id)
            yield answer
            return

        sources = {result.chunk.source for result in results}

        if _is_list_query(self.question) and sources:
            target_source = next(iter(sources))
            all_chunks = store.get_source_chunks(target_source)[:_MAX_LIST_CHUNKS]
            context_parts = []
            for chunk in all_chunks:
                content = chunk.content.replace("\n", " ")
                context_parts.append(f"{t('rag.source_prefix', source=chunk.source)}\n{content}")
        else:
            context_parts = []
            for result in results:
                source = result.chunk.source
                content = result.chunk.content.replace("\n", " ")
                context_parts.append(f"{t('rag.source_prefix', source=source)}\n{content}")

        context = "\n\n---\n\n".join(context_parts)
        prompt = t("rag.prompt_template", context=context, question=self.question)

        messages: list[dict[str, str]] = [
            {"role": "system", "content": self._system_prompt or _system_prompt()},
        ]

        if self._include_history:
            for msg in get_messages(self._session_id, limit=10):
                messages.append({"role": msg["role"], "content": msg["content"]})

        messages.append({"role": "user", "content": prompt})

        client = ollama.Client(host=settings.ollama_url)
        try:
            stream = client.chat(
                model=settings.chat_model,
                messages=messages,
                stream=True,
            )
        except Exception as exc:
            raise ChatError(
                t(
                    "rag.chat_error",
                    model=settings.chat_model,
                    error=str(exc),
                )
            ) from exc

        answer_parts: list[str] = []
        for response_chunk in stream:
            token = cast(str, response_chunk["message"]["content"])
            answer_parts.append(token)
            yield token

        answer = "".join(answer_parts).strip()
        self.sources = sorted({result.chunk.source for result in results})
        if self.sources:
            citations = " ".join(t("rag.citation", source=source) for source in self.sources)
            answer = f"{answer}\n\n{citations}"

        self.full_answer = answer
        add_message("user", self.question, session_id=self._session_id)
        add_message("assistant", answer, session_id=self._session_id)


def chat_stream(
    question: str,
    store: DocumentStore | None = None,
    embedder: EmbeddingClient | None = None,
    top_k: int | None = None,
    system_prompt: str | None = None,
    session_id: str = "default",
    include_history: bool = True,
) -> ChatStream:
    """Returns a streaming chat iterator for the UI."""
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
    """Beantwortet eine Frage per RAG über den gespeicherten Wissensbestand."""
    settings = get_settings()
    store = store or DocumentStore()
    embedder = embedder or EmbeddingClient()

    results = search(
        query=question,
        store=store,
        embedder=embedder,
        top_k=top_k,
    )

    if not results:
        add_message("user", question, session_id=session_id)
        answer = t("rag.no_results")
        add_message("assistant", answer, session_id=session_id)
        return answer

    sources = {result.chunk.source for result in results}

    # For "list all"-style queries, expand to all chunks of the most relevant source.
    if _is_list_query(question) and sources:
        target_source = next(iter(sources))
        all_chunks = store.get_source_chunks(target_source)[:_MAX_LIST_CHUNKS]
        context_parts = []
        for chunk in all_chunks:
            content = chunk.content.replace("\n", " ")
            context_parts.append(f"{t('rag.source_prefix', source=chunk.source)}\n{content}")
    else:
        context_parts = []
        for result in results:
            source = result.chunk.source
            content = result.chunk.content.replace("\n", " ")
            context_parts.append(f"{t('rag.source_prefix', source=source)}\n{content}")

    context = "\n\n---\n\n".join(context_parts)

    prompt = t("rag.prompt_template", context=context, question=question)

    messages: list[dict[str, str]] = [
        {"role": "system", "content": system_prompt or _system_prompt()},
    ]

    if include_history:
        for msg in get_messages(session_id, limit=10):
            messages.append({"role": msg["role"], "content": msg["content"]})

    messages.append({"role": "user", "content": prompt})

    client = ollama.Client(host=settings.ollama_url)
    try:
        response = client.chat(
            model=settings.chat_model,
            messages=messages,
        )
    except Exception as exc:
        raise ChatError(
            t(
                "rag.chat_error",
                model=settings.chat_model,
                error=str(exc),
            )
        ) from exc

    answer = cast(str, response["message"]["content"]).strip()

    # Append citations programmatically so the UI can reliably show sources
    # and the model cannot be tricked into fabricating them.
    source_names = sorted({result.chunk.source for result in results})
    if source_names:
        citations = " ".join(t("rag.citation", source=source) for source in source_names)
        answer = f"{answer}\n\n{citations}"

    add_message("user", question, session_id=session_id)
    add_message("assistant", answer, session_id=session_id)

    return answer
