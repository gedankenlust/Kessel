"""RAG-Chat über den Kessel-Inhalt."""

from __future__ import annotations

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


class ChatError(Exception):
    """Fehler während des RAG-Chats."""

    pass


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

    context_parts: list[str] = []
    sources: set[str] = set()
    for result in results:
        source = result.chunk.source
        sources.add(source)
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

    answer = cast(str, response["message"]["content"])

    add_message("user", question, session_id=session_id)
    add_message("assistant", answer, session_id=session_id)

    return answer
