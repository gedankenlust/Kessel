"""Tests für Bucket-Generierung und -Zuweisung."""

from pathlib import Path
from unittest.mock import MagicMock

from kessel.buckets import assign_buckets, extract_keywords, generate_bucket_name, list_buckets
from kessel.config import Settings, reset_settings
from kessel.ingest import ingest_text
from kessel.store import DocumentStore


def test_extract_keywords() -> None:
    text = "Python ist großartig. Python macht Spaß. Code mit Python. Python code."
    keywords = extract_keywords(text, top_n=2)
    assert "python" in keywords
    assert "code" in keywords


def test_generate_bucket_name_uses_keywords() -> None:
    name = generate_bucket_name("Python Code und Datenbanken", set())
    assert "python" in name or "code" in name or "datenbanken" in name


def test_generate_bucket_name_avoids_duplicates() -> None:
    name1 = generate_bucket_name("Python Code", set())
    name2 = generate_bucket_name("Python Code", {name1})
    assert name1 != name2


def test_assign_buckets_inherits_existing() -> None:
    reset_settings()
    settings = Settings(data_dir=Path("/tmp") / "kessel-bucket-test")
    settings.ensure_dirs()
    store = DocumentStore(settings=settings)

    # Vorhandenen Chunk mit bekanntem Bucket anlegen.
    existing_chunks = ingest_text("Katzen sind flauschig.", source="a")
    store.add(existing_chunks, [[1.0, 0.0] + [0.0] * 766], buckets=["haustiere"])

    # Neuer Chunk sehr ähnlich zu vorhandenem -> sollte Bucket erben.
    new_chunks = ingest_text("Katzen schlafen viel und sind flauschig.", source="b")
    buckets = assign_buckets(
        new_chunks,
        [[0.95, 0.05] + [0.0] * 766],
        store=store,
        embedder=MagicMock(),
        threshold=0.5,
    )
    assert buckets[0] == "haustiere"

    store.reset()


def test_assign_buckets_creates_new() -> None:
    reset_settings()
    settings = Settings(data_dir=Path("/tmp") / "kessel-bucket-test-new")
    settings.ensure_dirs()
    store = DocumentStore(settings=settings)

    new_chunks = ingest_text("Python ist eine Programmiersprache.", source="a")
    buckets = assign_buckets(
        new_chunks,
        [[0.0, 1.0] + [0.0] * 766],
        store=store,
        embedder=MagicMock(),
        threshold=0.1,
    )
    assert buckets[0] != "unbekannt"
    store.reset()


def test_list_buckets() -> None:
    reset_settings()
    settings = Settings(data_dir=Path("/tmp") / "kessel-list-buckets")
    settings.ensure_dirs()
    store = DocumentStore(settings=settings)

    chunks = ingest_text("Hallo Welt", source="test")
    store.add(chunks, [[0.5] * 768], buckets=["beispiel"])

    buckets = list_buckets(store)
    assert buckets == {"beispiel": 1}
    store.reset()
