"""Tests that drive the real window without a display."""

import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from kessel import desktop, rag, theme, worker
from kessel.buckets import TopicPoint
from kessel.config import get_settings, save_config
from kessel.desktop import KesselWindow, markdown_to_html
from kessel.i18n import t, tn
from kessel.ingest import ingest_file
from kessel.models import DocumentChunk
from kessel.settings_dialog import SettingsDialog
from kessel.store import DocumentStore
from kessel.topic_map import arrange
from tests.conftest import FakeEmbedder


@pytest.fixture(scope="session")
def qt_app() -> QApplication:
    app = QApplication.instance() or QApplication([])
    assert isinstance(app, QApplication)
    app.setStyleSheet(theme.stylesheet(False))
    return app


@pytest.fixture
def window(
    qt_app: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[KesselWindow]:
    settings = tmp_path / "window.ini"
    monkeypatch.setattr(
        desktop, "QSettings", lambda *_: QSettings(str(settings), QSettings.Format.IniFormat)
    )
    monkeypatch.setattr(worker, "EmbeddingClient", FakeEmbedder)
    monkeypatch.setattr(worker, "check_ollama_health", lambda: ([], None))
    monkeypatch.setattr(QMessageBox, "question", lambda *_, **__: QMessageBox.StandardButton.Yes)
    window = KesselWindow()
    window.show()
    yield window
    _wait(lambda: not window._workers)
    window.close()
    window.deleteLater()
    qt_app.processEvents()


def _wait(condition: Callable[[], object], seconds: float = 15) -> None:
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        QApplication.processEvents()
        time.sleep(0.005)


def _idle(window: KesselWindow) -> None:
    _wait(lambda: not window._workers)
    QApplication.processEvents()


def _add(window: KesselWindow, text: str) -> None:
    window._add_text.setPlainText(text)
    window._on_add_text()
    _idle(window)


def test_note_can_be_added_found_and_deleted(window: KesselWindow) -> None:
    _add(window, "The deposit is 2400 Euro.")
    assert window._add_text.toPlainText() == ""

    window._select_page("search")
    window._search_input.setText("deposit")
    window._on_search()
    _idle(window)
    assert window._search_results.count() == 2  # One card and the trailing stretch.

    window._select_page("library")
    _idle(window)
    window._on_delete(window._library[0][0])
    _idle(window)
    assert DocumentStore().count() == 0
    assert window._library_empty.isVisible()


def test_note_is_kept_if_saving_fails(
    window: KesselWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object, **__: object) -> list[list[float]]:
        raise RuntimeError("Ollama is not running")

    monkeypatch.setattr(FakeEmbedder, "embed_documents", fail)
    _add(window, "An important thought")
    assert window._add_text.toPlainText() == "An important thought"
    assert window._add_btn.isEnabled()
    assert window._toast is not None
    assert "Ollama is not running" in window._toast.label.text()


def test_clicking_a_topic_lists_its_content(window: KesselWindow) -> None:
    _add(window, "The deposit is 2400 Euro.")
    window._open_topic(next(iter(DocumentStore().bucket_counts())))
    _idle(window)
    assert window._page == "search"
    assert window._search_results.count() == 2


def test_failed_reimport_keeps_the_document(window: KesselWindow, tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("Keep me")
    window._import_paths([path])
    _idle(window)
    path.unlink()
    window._on_reingest(str(path.resolve()))
    _idle(window)
    assert DocumentStore().count() == 1


def test_folder_import_reports_problems(window: KesselWindow, tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "good.txt").write_text("Good")
    (folder / "broken.pdf").write_bytes(b"not a pdf")
    (folder / "movie.mp4").write_bytes(b"x")
    window._import_paths([folder])
    _idle(window)
    assert DocumentStore().count() == 1
    assert window._toast is not None
    assert "broken.pdf" in window._toast.label.text()


class _PausedReader:
    """Stands in for ``ingest_file`` and stops at one file until the test lets it go on."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.reached, self.resume = threading.Event(), threading.Event()

    def __call__(self, path: Path, progress: Callable[[int, int], None]) -> list[DocumentChunk]:
        if path.name == self.name:
            progress(1, 2)
            self.reached.set()
            assert self.resume.wait(15)
            progress(2, 2)
        return ingest_file(path)


def _pause_at(monkeypatch: pytest.MonkeyPatch, name: str) -> _PausedReader:
    reader = _PausedReader(name)
    monkeypatch.setattr(worker, "ingest_file", reader)
    return reader


def test_cancelled_import_keeps_finished_documents(
    window: KesselWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("a", "b", "c"):
        (tmp_path / f"{name}.txt").write_text(f"Text {name}")
    paths = [tmp_path / f"{name}.txt" for name in ("a", "b", "c")]
    reader = _pause_at(monkeypatch, "b.txt")
    window._import_paths(paths)
    assert window._cancel_btn.isVisible()
    _wait(reader.reached.is_set)

    window._cancel_btn.click()
    QApplication.processEvents()  # Delivers the page message sent before the click.
    assert window._activity_label.text() == t("import.cancelling")
    assert not window._cancel_btn.isVisible()
    reader.resume.set()
    _idle(window)

    assert list(DocumentStore().source_counts()) == [str(paths[0].resolve())]
    assert window._toast is not None
    assert t("toast.import_cancelled") in window._toast.label.text()
    assert tn("toast.saved", 1) in window._toast.label.text()
    assert window._add_btn.isEnabled()
    assert not window._activity_label.isVisible()

    window._import_paths(paths)
    _idle(window)
    assert DocumentStore().count() == 3


def test_cancelling_while_embedding_keeps_the_old_version(
    window: KesselWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "note.txt"
    path.write_text("Old version")
    window._import_paths([path])
    _idle(window)
    path.write_text("New version")

    embed = FakeEmbedder.embed_documents

    def cancel_then_embed(*args: object, **kwargs: object) -> list[list[float]]:
        for running in window._imports:
            running.cancel()
        return embed(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(FakeEmbedder, "embed_documents", cancel_then_embed)
    window._on_reingest(str(path.resolve()))
    _idle(window)
    chunks = DocumentStore().get_source_chunks(str(path.resolve()))
    assert [chunk.content for chunk in chunks] == ["Old version"]


def test_waiting_imports_keep_the_app_busy_and_can_be_cancelled(
    window: KesselWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("a", "b", "c"):
        (tmp_path / f"{name}.txt").write_text(f"Text {name}")
    reader = _pause_at(monkeypatch, "b.txt")
    window._import_paths([tmp_path / "a.txt"])
    _wait(lambda: DocumentStore().count() == 1)
    window._import_paths([tmp_path / "b.txt"])
    _wait(reader.reached.is_set)
    window._import_paths([tmp_path / "c.txt"])
    _wait(lambda: len(window._imports) == 2)
    assert not window._add_btn.isEnabled()
    assert window._cancel_btn.isVisible()

    window._cancel_btn.click()
    reader.resume.set()
    _idle(window)
    assert DocumentStore().count() == 1
    assert window._add_btn.isEnabled()


def test_chat_round_trip(window: KesselWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    _add(window, "The deposit is 2400 Euro.")
    answers = iter(["2400 Euro [K1].", '{"supported": true}'])
    monkeypatch.setattr(rag, "ask", lambda *_, **__: next(answers))
    window._select_page("chat")
    window._chat_input.setPlainText("How high is the deposit?")
    window._on_chat()
    assert not window._send_btn.isEnabled()
    _idle(window)
    texts = [label.text() for label in window._chat_scroll.findChildren(QLabel, "chatBubbleText")]
    assert len(texts) == 2
    assert "2400 Euro <b>[1]</b>" in texts[1]
    assert window._typing_row is None


def test_outdated_index_is_rebuilt_on_start(
    window: KesselWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add(window, "Hello")
    monkeypatch.setattr(worker, "EmbeddingClient", lambda: FakeEmbedder("new"))
    window._check_health()
    _idle(window)
    _idle(window)
    assert not DocumentStore().needs_rebuild("new|1")


def test_language_change_rebuilds_the_window(
    window: KesselWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("KESSEL_LANGUAGE")
    monkeypatch.setattr(desktop, "list_models", lambda: ["gemma4:e4b"])

    def choose_german(dialog: SettingsDialog) -> int:
        dialog._language.setCurrentIndex(dialog._language.findData("de"))
        dialog._chat_model.setCurrentText("gemma4:e4b")
        dialog._save()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec", choose_german)
    window._open_settings()
    _idle(window)
    assert window._page_title.text() == "Hinzufügen"
    assert get_settings().chat_model == "gemma4:e4b"


def test_settings_show_configured_models(window: KesselWindow) -> None:
    save_config(get_settings())
    dialog = SettingsDialog(window, models=["a", "b"])
    assert dialog._chat_model.currentText() == get_settings().chat_model
    dialog.close()


def test_chat_text_cannot_inject_html_or_remote_images() -> None:
    rendered = markdown_to_html("<script>x</script> ![a](https://tracker.test/p.png) **b** [K2]")
    assert "<script" not in rendered
    assert "<img" not in rendered
    assert "<strong>b</strong>" in rendered
    assert "<b>[2]</b>" in rendered


@pytest.mark.parametrize("count", [0, 1, 2, 12, 60])
def test_map_circles_stay_inside_and_apart(count: int) -> None:
    points = [TopicPoint(str(i), 1 + i % 7, 0.5, 0.5) for i in range(count)]
    circles = arrange(points, 900, 600)
    for index, (center, radius) in enumerate(circles):
        assert radius <= center.x() <= 900 - radius
        assert radius <= center.y() <= 600 - radius
        for other, other_radius in circles[index + 1 :]:
            distance = ((center.x() - other.x()) ** 2 + (center.y() - other.y()) ** 2) ** 0.5
            assert distance > (radius + other_radius) * 0.9
