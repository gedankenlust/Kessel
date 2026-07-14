"""Automatische Bucket-Zuweisung für Kessel-Chunks."""

from __future__ import annotations

import re
import string
from collections import Counter
from typing import Any

import ollama

from kessel.config import get_settings
from kessel.embeddings import EmbeddingClient
from kessel.models import DocumentChunk
from kessel.store import DocumentStore

# Cosinus-Distanz: 0 = identisch, 2 = maximal verschieden.
DEFAULT_BUCKET_THRESHOLD = 0.35

# Häufige deutsche und englische Stopwords.
STOPWORDS = {
    # Deutsch
    "der",
    "die",
    "das",
    "den",
    "dem",
    "des",
    "ein",
    "eine",
    "einer",
    "eines",
    "einem",
    "einen",
    "und",
    "oder",
    "aber",
    "sondern",
    "mit",
    "für",
    "auf",
    "an",
    "in",
    "von",
    "zu",
    "bei",
    "nach",
    "aus",
    "über",
    "unter",
    "durch",
    "gegen",
    "um",
    "als",
    "wie",
    "so",
    "dass",
    "daß",
    "wenn",
    "weil",
    "ob",
    "ist",
    "sind",
    "war",
    "waren",
    "wird",
    "werden",
    "wurde",
    "wurden",
    "hat",
    "haben",
    "hatte",
    "hatten",
    "kann",
    "können",
    "könnte",
    "muss",
    "müssen",
    "soll",
    "sollen",
    "will",
    "wollen",
    "darf",
    "dürfen",
    "mag",
    "mögen",
    "ich",
    "du",
    "er",
    "sie",
    "es",
    "wir",
    "ihr",
    "man",
    "mein",
    "dein",
    "sein",
    "unser",
    "euer",
    "dieser",
    "diese",
    "dieses",
    "jener",
    "jene",
    "jenes",
    "welcher",
    "welche",
    "welches",
    "was",
    "wer",
    "wo",
    "wann",
    "warum",
    "ja",
    "nein",
    "nicht",
    "kein",
    "keine",
    "auch",
    "nur",
    "schon",
    "noch",
    "immer",
    "oft",
    "hier",
    "dort",
    "jetzt",
    "dann",
    "vor",
    "wieder",
    # Englisch
    "the",
    "a",
    "and",
    "or",
    "but",
    "of",
    "to",
    "for",
    "on",
    "with",
    "at",
    "by",
    "from",
    "as",
    "is",
    "are",
    "were",
    "be",
    "been",
    "being",
    "have",
    "has",
    "had",
    "do",
    "does",
    "did",
    "would",
    "could",
    "should",
    "may",
    "might",
    "must",
    "can",
    "shall",
    "this",
    "that",
    "these",
    "those",
    "i",
    "you",
    "he",
    "she",
    "it",
    "we",
    "they",
    "me",
    "him",
    "her",
    "us",
    "them",
    "my",
    "your",
    "his",
    "its",
    "our",
    "their",
    "what",
    "which",
    "who",
    "when",
    "where",
    "why",
    "how",
    "all",
    "each",
    "every",
    "both",
    "few",
    "more",
    "most",
    "other",
    "some",
    "such",
    "no",
    "not",
    "only",
    "own",
    "same",
    "than",
    "too",
    "very",
}


def extract_keywords(text: str, top_n: int = 3) -> list[str]:
    """Extrahiert die häufigsten sinnvollen Wörter aus einem Text."""
    text = text.lower()
    text = text.translate(str.maketrans("", "", string.punctuation))
    tokens = re.findall(r"\b[a-zäöüß]{3,}\b", text)
    tokens = [t for t in tokens if t not in STOPWORDS and not t.isdigit()]

    if not tokens:
        return []

    counts = Counter(tokens)
    return [word for word, _ in counts.most_common(top_n)]


def generate_bucket_name(text: str, existing_buckets: set[str]) -> str:
    """Erzeugt einen neuen Bucket-Namen aus Keywords oder einem Fallback."""
    keywords = extract_keywords(text, top_n=3)
    base = "-".join(keywords) if keywords else "thema"
    base = re.sub(r"[^a-z0-9-]", "", base).strip("-") or "thema"

    if base not in existing_buckets:
        return base

    counter = 1
    while f"{base}-{counter}" in existing_buckets:
        counter += 1
    return f"{base}-{counter}"


def assign_buckets(
    chunks: list[DocumentChunk],
    embeddings: list[list[float]],
    store: DocumentStore | None = None,
    embedder: EmbeddingClient | None = None,
    threshold: float = DEFAULT_BUCKET_THRESHOLD,
) -> list[str]:
    """Weist jedem Chunk einen Bucket zu.

    Wenn ein ähnlicher Chunk in der Datenbank existiert, wird dessen Bucket
    übernommen. Sonst wird ein neuer Bucket-Name generiert.
    """
    store = store or DocumentStore()
    embedder = embedder or EmbeddingClient()

    # Alle vorhandenen Buckets sammeln.
    all_data: Any = store.collection.get(include=["metadatas"])
    existing_buckets: set[str] = set()
    for metadata in all_data.get("metadatas", []):
        bucket = metadata.get("bucket")
        if bucket:
            existing_buckets.add(bucket)

    bucket_names: list[str] = []

    for chunk, embedding in zip(chunks, embeddings, strict=False):
        nearest = store.search(query_embedding=embedding, top_k=1)

        assigned = None
        if nearest and nearest[0]["distance"] < threshold:
            assigned = nearest[0]["metadata"].get("bucket")

        if assigned is None:
            assigned = generate_bucket_name(chunk.content, existing_buckets)
            existing_buckets.add(assigned)

        bucket_names.append(assigned)

    return bucket_names


def list_buckets(store: DocumentStore | None = None) -> dict[str, int]:
    """Gibt alle Buckets mit der Anzahl ihrer Chunks zurück."""
    store = store or DocumentStore()
    all_data: Any = store.collection.get(include=["metadatas"])

    counts: dict[str, int] = {}
    for metadata in all_data.get("metadatas", []):
        bucket = metadata.get("bucket", "unbekannt")
        counts[bucket] = counts.get(bucket, 0) + 1

    return dict(sorted(counts.items(), key=lambda x: x[1], reverse=True))


def _sample_bucket_contents(bucket: str, store: DocumentStore, max_samples: int = 5) -> str:
    """Holt eine Stichprobe an Inhalten für einen Bucket."""
    results = store.search(
        query_embedding=[0.0] * 768,
        top_k=max_samples,
        filter_bucket=bucket,
    )
    samples = [r["content"].replace("\n", " ")[:200] for r in results]
    return "\n---\n".join(samples)


def refine_bucket_name(bucket: str, store: DocumentStore | None = None) -> str | None:
    """Generiert einen prägnanten Bucket-Namen mit dem LLM."""
    store = store or DocumentStore()
    settings = get_settings()

    samples = _sample_bucket_contents(bucket, store)
    if not samples:
        return None

    prompt = (
        "Du sortierst Notizen in Themen-Eimer. "
        "Gib diesem Eimer einen sehr kurzen, prägnanten Namen. "
        "Nur 1 bis 3 Wörter, kleinbuchstaben, Bindestriche erlaubt. "
        "Keine Erklärung, nur den Namen.\n\n"
        f"Aktueller Name: {bucket}\n"
        f"Beispielinhalte:\n{samples}\n\n"
        "Neuer Name:"
    )

    try:
        client = ollama.Client(host=settings.ollama_url)
        response = client.chat(
            model=settings.chat_model,
            messages=[{"role": "user", "content": prompt}],
        )
        name = response["message"]["content"].strip().lower()
        name = re.sub(r"[^a-z0-9-]", "", name).strip("-")
        return name if name else None
    except Exception:
        return None


def refine_all_bucket_names(store: DocumentStore | None = None) -> dict[str, str]:
    """Benennt alle Buckets mit Hilfe des LLM um und gibt alte→neue Namen zurück."""
    store = store or DocumentStore()
    buckets = list_buckets(store)
    mapping: dict[str, str] = {}

    for old_name in buckets:
        new_name = refine_bucket_name(old_name, store)
        if new_name and new_name != old_name:
            # Duplikate vermeiden.
            counter = 1
            unique = new_name
            while unique in mapping.values() or unique in buckets and unique != old_name:
                unique = f"{new_name}-{counter}"
                counter += 1
            mapping[old_name] = unique
            store.rename_bucket(old_name, unique)

    return mapping
