"""Automatic topics ("buckets"): assignment, naming and layout of the topic map."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

import numpy as np

from kessel.config import get_settings
from kessel.i18n import t
from kessel.llm import ask
from kessel.models import DocumentChunk
from kessel.stopwords import STOPWORDS
from kessel.store import DocumentStore, normalize

_SAMPLE_CHUNKS = 5
_SAMPLE_CHARS = 300


def extract_keywords(text: str, top_n: int = 2) -> list[str]:
    """Return the most frequent meaningful words of a text."""
    words = re.findall(r"[^\W\d_]{3,}", text.lower())
    counts = Counter(word for word in words if word not in STOPWORDS)
    return [word for word, _ in counts.most_common(top_n)]


def slugify(name: str) -> str:
    """Turn a name into a lowercase, hyphenated topic label; umlauts are kept."""
    return re.sub(r"[\W_]+", "-", name.lower()).strip("-")


def topic_title(name: str) -> str:
    """Return a topic name for display. Names chosen by the user stay as they are."""
    if name != name.lower() or " " in name:
        return name
    return " ".join(word[:1].upper() + word[1:] for word in name.split("-"))


def unique_name(base: str, taken: Iterable[str]) -> str:
    """Append a counter if the name is already in use."""
    used = set(taken)
    name, counter = base, 2
    while name in used:
        name = f"{base}-{counter}"
        counter += 1
    return name


def generate_bucket_name(text: str, existing: Iterable[str]) -> str:
    """Derive a new topic name from the most frequent words."""
    return unique_name(slugify("-".join(extract_keywords(text))) or t("topics.unnamed"), existing)


class TopicAssigner:
    """Sort documents into the closest existing topic, or open a new one.

    A document is assigned as a whole, so one file never scatters across topics.
    """

    def __init__(self, min_similarity: float) -> None:
        self._min_similarity = min_similarity
        self._sums: dict[str, np.ndarray] = {}

    @classmethod
    def from_store(cls, store: DocumentStore, min_similarity: float) -> TopicAssigner:
        """Start with the topics already present in the store."""
        assigner = cls(min_similarity)
        for name, vector in store.iter_vectors():
            assigner._add(name, normalize(vector))
        return assigner

    def _add(self, name: str, vector: np.ndarray) -> None:
        self._sums[name] = self._sums[name] + vector if name in self._sums else vector

    def assign(self, chunks: Sequence[DocumentChunk], vectors: Sequence[Sequence[float]]) -> str:
        """Return the topic for one document and remember its embedding."""
        total = normalize(np.asarray(vectors, dtype=np.float32)).sum(axis=0)
        center = normalize(total)
        best, best_similarity = "", self._min_similarity
        for name, topic_sum in self._sums.items():
            similarity = float(normalize(topic_sum) @ center)
            if similarity >= best_similarity:
                best, best_similarity = name, similarity
        if not best:
            best = generate_bucket_name("\n".join(chunk.content for chunk in chunks), self._sums)
        self._add(best, total)
        return best

    def assign_many(
        self, chunks: Sequence[DocumentChunk], vectors: Sequence[Sequence[float]]
    ) -> list[str]:
        """Return one topic per chunk, deciding once per source."""
        positions: dict[str, list[int]] = {}
        for position, chunk in enumerate(chunks):
            positions.setdefault(chunk.source, []).append(position)
        topics = [""] * len(chunks)
        for members in positions.values():
            topic = self.assign([chunks[i] for i in members], [vectors[i] for i in members])
            for i in members:
                topics[i] = topic
        return topics


def refine_all_bucket_names(store: DocumentStore | None = None) -> dict[str, str]:
    """Let the chat model find better topic names; returns old -> new."""
    store = store or DocumentStore()
    names = list(store.bucket_counts())
    chosen_by_user = store.named_topics()
    renamed: dict[str, str] = {}
    for old_name in names:
        if old_name in chosen_by_user:
            continue
        samples = "\n---\n".join(
            chunk.content[:_SAMPLE_CHARS].replace("\n", " ")
            for chunk in store.get_bucket_chunks(old_name, limit=_SAMPLE_CHUNKS)
        )
        answer = ask(
            get_settings().chat_model,
            [{"role": "user", "content": t("topics.refine_prompt", samples=samples)}],
        )
        base = slugify(" ".join(answer.splitlines()[0].split()[:3])) if answer else ""
        if not base or base == old_name:
            continue
        new_name = unique_name(base, [name for name in names if name != old_name])
        store.rename_bucket(old_name, new_name)
        names[names.index(old_name)] = new_name
        renamed[old_name] = new_name
    return renamed


def rename_topic(store: DocumentStore, old_name: str, new_name: str) -> str:
    """Give a topic the name the user wants; an existing name merges both topics."""
    new_name = " ".join(new_name.split())
    if not new_name or new_name in (old_name, topic_title(old_name)):
        return old_name
    # Typing the visible name of another topic means that topic.
    known = {topic_title(name): name for name in store.bucket_counts()}
    new_name = known.get(new_name, new_name)
    store.rename_bucket(old_name, new_name)
    store.set_named_topics(store.named_topics() | {new_name})
    return new_name


def move_source(store: DocumentStore, source: str, topic: str) -> str:
    """Put a document into an existing topic or a new one."""
    topic = " ".join(topic.split())
    if not topic:
        raise ValueError(t("error.topic_name"))
    known = {topic_title(name): name for name in store.bucket_counts()}
    name = known.get(topic, topic)
    store.move_source(source, name)
    if name not in known.values():
        store.set_named_topics(store.named_topics() | {name})
    return name


@dataclass(frozen=True)
class TopicPoint:
    """A topic on the map; coordinates range from 0 to 1."""

    name: str
    count: int
    x: float
    y: float


def topic_map(store: DocumentStore) -> list[TopicPoint]:
    """Project all topics onto a plane so that related topics end up close together."""
    sums: dict[str, np.ndarray] = {}
    counts: Counter[str] = Counter()
    for name, vector in store.iter_vectors():
        sums[name] = sums[name] + vector if name in sums else vector
        counts[name] += 1
    if not sums:
        return []

    names = sorted(sums)
    centers = normalize(np.stack([sums[name] for name in names]))
    centered = centers - centers.mean(axis=0)
    left, scale, _ = np.linalg.svd(centered, full_matrices=False)
    plane = np.zeros((len(names), 2))
    axes = min(2, len(scale))
    plane[:, :axes] = left[:, :axes] * scale[:axes]

    low, span = plane.min(axis=0), np.ptp(plane, axis=0)
    positions = np.where(span > 1e-6, (plane - low) / np.where(span > 1e-6, span, 1), 0.5)
    if len(names) > 2:
        # A single outlier would squeeze everything else into a corner. Blending in the ranks
        # uses the whole area and keeps the order along both axes.
        ranks = plane.argsort(axis=0).argsort(axis=0) / (len(names) - 1)
        positions = (positions + 2 * ranks) / 3
    return [
        TopicPoint(name, counts[name], float(x), float(y))
        for name, (x, y) in zip(names, positions, strict=True)
    ]
