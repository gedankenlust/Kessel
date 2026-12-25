"""Tests for backup and restore."""

import json
import zipfile
from pathlib import Path

import pytest

from kessel import chat_history
from kessel.backup import create_backup, restore_backup
from kessel.buckets import rename_topic
from kessel.indexing import Indexer
from kessel.ingest import ingest_text
from kessel.search import search
from kessel.store import DocumentStore
from tests.conftest import FakeEmbedder


@pytest.fixture
def filled(store: DocumentStore, embedder: FakeEmbedder) -> DocumentStore:
    indexer = Indexer(store, embedder)  # type: ignore[arg-type]
    indexer.add(ingest_text("The deposit is 2400 Euro.", source="/docs/rent.md"))
    indexer.add(ingest_text("Example Author says people waste time.", source="/docs/essay.md"))
    chat_history.add_message("user", "How high is the deposit?", session_id="a")
    rename_topic(store, next(iter(store.bucket_counts())), "My Flat")
    return store


def test_backup_brings_everything_back(
    filled: DocumentStore, embedder: FakeEmbedder, tmp_path: Path
) -> None:
    path = tmp_path / "kessel.zip"

    def content() -> tuple[object, ...]:
        sources = sorted(filled.sources(), key=lambda info: info.source)
        return sources, filled.export()[0], chat_history.export_all()

    before = content()
    assert create_backup(filled, path) == 2
    filled.reset()
    chat_history.clear_all()
    chat_history.add_message("user", "Something newer", session_id="b")

    assert restore_backup(filled, path) == 2
    assert content() == before
    assert filled.named_topics() == {"My Flat"}
    assert not filled.needs_rebuild(embedder.signature)
    for query in ("deposit", "Example Author"):
        results = search(query, store=filled, embedder=embedder)  # type: ignore[arg-type]
        assert query in results[0].chunk.content


def test_empty_library_can_be_backed_up(store: DocumentStore, tmp_path: Path) -> None:
    path = tmp_path / "kessel.zip"
    assert create_backup(store, path) == 0
    assert restore_backup(store, path) == 0
    assert store.count() == 0


def _damaged(path: Path, name: str, content: str) -> None:
    with zipfile.ZipFile(path) as archive:
        files = {entry: archive.read(entry) for entry in archive.namelist()}
    files[name] = content.encode()
    with zipfile.ZipFile(path, "w") as archive:
        for entry, data in files.items():
            archive.writestr(entry, data)


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("kessel-backup.json", "{}"),
        ("kessel-backup.json", json.dumps({"format": 99})),
        ("chunks.jsonl", '{"broken":'),
        ("chunks.jsonl", ""),
        ("vectors.npy", "x"),
        ("chats.json", '[{"role": "user"}]'),
    ],
)
def test_damaged_backup_changes_nothing(
    filled: DocumentStore, tmp_path: Path, name: str, content: str
) -> None:
    path = tmp_path / "kessel.zip"
    create_backup(filled, path)
    _damaged(path, name, content)
    with pytest.raises(ValueError):
        restore_backup(filled, path)
    assert filled.count() == 2
    assert len(chat_history.export_all()) == 1


def test_other_files_are_not_backups(filled: DocumentStore, tmp_path: Path) -> None:
    path = tmp_path / "photo.zip"
    path.write_bytes(b"no zip at all")
    for wrong in (path, tmp_path / "missing.zip"):
        with pytest.raises(ValueError, match=wrong.name):
            restore_backup(filled, wrong)
    assert filled.count() == 2


def test_failed_backup_keeps_the_older_one(
    filled: DocumentStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "kessel.zip"
    path.write_bytes(b"older backup")

    def fail() -> None:
        raise OSError("disk full")

    monkeypatch.setattr(chat_history, "export_all", fail)
    with pytest.raises(OSError, match="disk full"):
        create_backup(filled, path)
    assert path.read_bytes() == b"older backup"
    assert [file.name for file in tmp_path.iterdir() if file.is_file()] == ["kessel.zip"]
