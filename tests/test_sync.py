"""Tests for watched folders."""

from collections.abc import Callable
from pathlib import Path

import pytest

from kessel import worker
from kessel.store import DocumentStore
from kessel.sync import find_changes, is_same_or_inside
from kessel.worker import ImportSummary, Worker
from tests.conftest import FakeEmbedder

Sync = Callable[[], ImportSummary]


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    folder = tmp_path / "notes"
    folder.mkdir()
    (folder / "a.txt").write_text("The deposit is 2400 Euro.")
    (folder / "b.txt").write_text("Example Author says people waste time.")
    (folder / "movie.mp4").write_bytes(b"x")
    return folder


@pytest.fixture
def sync(folder: Path, monkeypatch: pytest.MonkeyPatch) -> Sync:
    """Look for changes and import them, like the window does."""
    monkeypatch.setattr(worker, "EmbeddingClient", FakeEmbedder)

    def run() -> ImportSummary:
        changes = find_changes(DocumentStore(), [str(folder)])
        outcome: list[ImportSummary] = []
        task = Worker("sync", changes=changes)
        task.succeeded.connect(outcome.append)
        task.run()
        return outcome[0]

    return run


def _contents() -> set[str]:
    return {chunk.content for chunk in DocumentStore().export()[0]}


def test_new_changed_and_deleted_files_are_followed(folder: Path, sync: Sync) -> None:
    assert sync().saved == 2
    assert not find_changes(DocumentStore(), [str(folder)])

    (folder / "a.txt").write_text("The deposit is 3000 Euro now.")
    (folder / "b.txt").unlink()
    (folder / "sub").mkdir()
    (folder / "sub" / "c.txt").write_text("A new note")
    summary = sync()
    assert (summary.saved, summary.removed) == (2, 1)
    assert _contents() == {"The deposit is 3000 Euro now.", "A new note"}
    assert not find_changes(DocumentStore(), [str(folder)])


def test_emptied_file_leaves_no_old_text(folder: Path, sync: Sync) -> None:
    sync()
    (folder / "a.txt").write_text("")
    sync()
    assert _contents() == {"Example Author says people waste time."}


def test_unreachable_folder_never_empties_the_library(
    folder: Path, sync: Sync, tmp_path: Path
) -> None:
    sync()
    folder.rename(tmp_path / "unplugged")
    assert not find_changes(DocumentStore(), [str(folder)])
    assert DocumentStore().count() == 2


def test_documents_added_by_hand_are_never_removed(folder: Path, sync: Sync) -> None:
    extra = folder / "extra.txt"
    extra.write_text("Added by hand")
    task = Worker("ingest", paths=[extra])
    task.run()
    extra.unlink()
    sync()
    assert "Added by hand" in _contents()


def test_document_deleted_in_kessel_stays_away_until_it_changes(folder: Path, sync: Sync) -> None:
    sync()
    DocumentStore().delete_source(str((folder / "a.txt").resolve()))
    assert not find_changes(DocumentStore(), [str(folder)])


def test_damaged_file_is_reported_once(folder: Path, sync: Sync) -> None:
    (folder / "broken.pdf").write_bytes(b"not a pdf")
    assert "broken.pdf" in sync().errors[0]
    assert not find_changes(DocumentStore(), [str(folder)])


def test_folders_inside_a_watched_one_are_covered(folder: Path, tmp_path: Path) -> None:
    assert is_same_or_inside(str(folder), [str(folder)])
    assert is_same_or_inside(str(folder / "sub"), [str(folder)])
    assert not is_same_or_inside(str(tmp_path), [str(folder)])
    assert not is_same_or_inside(f"{folder}-other", [str(folder)])
