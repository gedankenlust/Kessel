"""Tests that drive the real window without a display."""

import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QAccessible
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from kessel import desktop, worker
from kessel.buckets import TopicPoint
from kessel.config import get_settings, save_config
from kessel.desktop import KesselWindow
from kessel.dialogs import DocumentDialog
from kessel.i18n import t, tn
from kessel.ingest import ingest_file
from kessel.models import DocumentChunk
from kessel.pages import library, topics
from kessel.pages.base import Card
from kessel.settings_dialog import SettingsDialog
from kessel.store import DocumentStore
from kessel.topic_map import arrange
from tests.conftest import FakeEmbedder
from tests.window import add_note, idle, wait


def test_note_can_be_added_found_and_deleted(window: KesselWindow) -> None:
    add_note(window, "The deposit is 2400 Euro.")
    assert window.add_page.note.toPlainText() == ""

    window.select_page("search")
    window.search_page.input.setText("deposit")
    window.search_page.search()
    idle(window)
    assert len(window.search_page.results.cards()) == 1

    window.select_page("library")
    idle(window)
    window.library_page.delete(window.library_page.sources[0].source)
    idle(window)
    assert DocumentStore().count() == 0
    assert window.library_page.empty.isVisible()


def test_note_is_kept_if_saving_fails(
    window: KesselWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object, **__: object) -> list[list[float]]:
        raise RuntimeError("Ollama is not running")

    monkeypatch.setattr(FakeEmbedder, "embed_documents", fail)
    add_note(window, "An important thought")
    assert window.add_page.note.toPlainText() == "An important thought"
    assert window.add_page.save_button.isEnabled()
    assert window._toast is not None
    assert "Ollama is not running" in window._toast.label.text()


def test_clicking_a_topic_lists_its_content(window: KesselWindow) -> None:
    add_note(window, "The deposit is 2400 Euro.")
    window.open_topic(next(iter(DocumentStore().bucket_counts())))
    idle(window)
    assert window._page == "search"
    assert len(window.search_page.results.cards()) == 1


def test_failed_reimport_keeps_the_document(window: KesselWindow, tmp_path: Path) -> None:
    path = tmp_path / "note.txt"
    path.write_text("Keep me")
    window.import_paths([path])
    idle(window)
    path.unlink()
    window.library_page.reingest(str(path.resolve()))
    idle(window)
    assert DocumentStore().count() == 1


def test_folder_import_reports_problems(window: KesselWindow, tmp_path: Path) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "good.txt").write_text("Good")
    (folder / "broken.pdf").write_bytes(b"not a pdf")
    (folder / "movie.mp4").write_bytes(b"x")
    window.import_paths([folder])
    idle(window)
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
    window.import_paths(paths)
    assert window._cancel_btn.isVisible()
    wait(reader.reached.is_set)

    window._cancel_btn.click()
    QApplication.processEvents()  # Delivers the page message sent before the click.
    assert window._activity_label.text() == t("import.cancelling")
    assert not window._cancel_btn.isVisible()
    reader.resume.set()
    idle(window)

    assert list(DocumentStore().source_counts()) == [str(paths[0].resolve())]
    assert window._toast is not None
    assert t("toast.import_cancelled") in window._toast.label.text()
    assert tn("toast.saved", 1) in window._toast.label.text()
    assert window.add_page.save_button.isEnabled()
    assert not window._activity_label.isVisible()

    window.import_paths(paths)
    idle(window)
    assert DocumentStore().count() == 3


def test_cancelling_while_embedding_keeps_the_old_version(
    window: KesselWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "note.txt"
    path.write_text("Old version")
    window.import_paths([path])
    idle(window)
    path.write_text("New version")

    embed = FakeEmbedder.embed_documents

    def cancel_then_embed(*args: object, **kwargs: object) -> list[list[float]]:
        for running in window._imports:
            running.cancel()
        return embed(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(FakeEmbedder, "embed_documents", cancel_then_embed)
    window.library_page.reingest(str(path.resolve()))
    idle(window)
    chunks = DocumentStore().get_source_chunks(str(path.resolve()))
    assert [chunk.content for chunk in chunks] == ["Old version"]


def test_waiting_imports_keep_the_app_busy_and_can_be_cancelled(
    window: KesselWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("a", "b", "c"):
        (tmp_path / f"{name}.txt").write_text(f"Text {name}")
    reader = _pause_at(monkeypatch, "b.txt")
    window.import_paths([tmp_path / "a.txt"])
    wait(lambda: DocumentStore().count() == 1)
    window.import_paths([tmp_path / "b.txt"])
    wait(reader.reached.is_set)
    window.import_paths([tmp_path / "c.txt"])
    wait(lambda: len(window._imports) == 2)
    assert not window.add_page.save_button.isEnabled()
    assert window._cancel_btn.isVisible()

    window._cancel_btn.click()
    reader.resume.set()
    idle(window)
    assert DocumentStore().count() == 1
    assert window.add_page.save_button.isEnabled()


def test_outdated_index_is_rebuilt_on_start(
    window: KesselWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    add_note(window, "Hello")
    monkeypatch.setattr(worker, "EmbeddingClient", lambda: FakeEmbedder("new"))
    window._check_health()
    idle(window)
    idle(window)
    assert not DocumentStore().needs_rebuild("new|1")


def test_language_change_rebuilds_the_window(
    window: KesselWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("KESSEL_LANGUAGE")

    def choose_german(dialog: SettingsDialog) -> int:
        dialog._language.setCurrentIndex(dialog._language.findData("de"))
        dialog._models["chat_model"].setCurrentText("gemma4:e4b")
        dialog._save()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec", choose_german)
    window._open_settings()
    idle(window)
    assert window._page_title.text() == "Hinzufügen"
    assert get_settings().chat_model == "gemma4:e4b"


def test_settings_show_configured_models(window: KesselWindow) -> None:
    save_config(get_settings())
    dialog = SettingsDialog(window)
    dialog.set_models(["a", "b"])
    box = dialog._models["chat_model"]
    assert box.currentText() == get_settings().chat_model
    assert [box.itemText(index) for index in range(box.count())] == ["a", "b"]
    dialog.close()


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


def test_card_is_clicked_only_with_the_left_button_and_inside(window: KesselWindow) -> None:
    card = Card("resultCard")
    card.resize(100, 40)
    clicks: list[bool] = []
    card.clicked.connect(lambda: clicks.append(True))
    left, right = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton
    QTest.mouseClick(card, right, pos=QPoint(10, 10))
    QTest.mousePress(card, left, pos=QPoint(10, 10))
    QTest.mouseRelease(card, left, pos=QPoint(10, 200))
    assert clicks == []
    QTest.mouseClick(card, left, pos=QPoint(10, 10))
    QTest.keyClick(card, Qt.Key.Key_Return)
    assert len(clicks) == 2


def _fill(count: int) -> None:
    chunks = [
        DocumentChunk(
            id=str(number),
            content=f"Text {number}",
            source=f"/docs/note-{number:04}.md",
            index=0,
            bucket="garden" if number % 2 else "kitchen-table",
            created_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=number),
        )
        for number in range(count)
    ]
    DocumentStore().replace_all(chunks, [[1.0, 0.0]] * count, "fake|1")


def _titles(window: KesselWindow) -> list[str]:
    return [card.accessibleName() for card in window.library_page.list.cards()]


def test_long_library_is_built_while_scrolling(window: KesselWindow) -> None:
    _fill(500)
    window.select_page("library")
    idle(window)
    assert len(window.library_page.sources) == 500
    assert len(_titles(window)) < 200

    bar = window.library_page.list.verticalScrollBar()

    def scroll_down() -> bool:
        bar.setValue(bar.maximum())
        return len(_titles(window)) == 500

    wait(scroll_down)
    assert _titles(window)[-1] == "note-0499.md"


def test_library_can_be_filtered_and_sorted(window: KesselWindow) -> None:
    _fill(30)
    window.select_page("library")
    idle(window)
    page = window.library_page
    assert _titles(window)[0] == "note-0000.md"
    page.order.setCurrentIndex(page.order.findData("newest"))
    assert _titles(window)[0] == "note-0029.md"
    page.filter.setText("Kitchen Table")
    wait(lambda: len(_titles(window)) == 15)
    page.filter.setText("0007")
    wait(lambda: _titles(window) == ["note-0007.md"])


def test_document_opens_at_the_section_that_was_found(
    window: KesselWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "long.txt"
    path.write_text("\n\n".join(f"\N{TOMATO} Paragraph {n}. " + "Words. " * 30 for n in range(40)))
    window.import_paths([path])
    idle(window)
    chunk = DocumentStore().get_source_chunks(str(path.resolve()))[8]

    shown: list[DocumentDialog] = []

    def show(dialog: DocumentDialog) -> int:
        dialog.show()
        shown.append(dialog)
        return 0

    monkeypatch.setattr(DocumentDialog, "exec", show)
    window.open_document(chunk.source, chunk.id)
    idle(window)
    dialog = shown[0]
    assert dialog.span is not None
    text = dialog.text.toPlainText()
    assert text[slice(*dialog.span)].strip() == chunk.content.strip()
    marked = dialog._cursor(*dialog.span)
    assert marked.selectedText().replace("\u2029", "\n") == text[slice(*dialog.span)]
    assert dialog.text.verticalScrollBar().value() > 0

    dialog.find_input.setText("Paragraph 39.")
    dialog.find_next()
    assert dialog.text.textCursor().selectedText() == "Paragraph 39."
    dialog.close()


def test_topic_can_be_renamed_and_document_moved(
    window: KesselWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    _fill(4)
    window.select_page("topics")
    idle(window)
    monkeypatch.setattr(topics, "ask_text", lambda *_: "My Garden")
    window.topics_page._on_rename("garden")
    idle(window)
    assert DocumentStore().bucket_counts() == {"My Garden": 2, "kitchen-table": 2}

    window.select_page("library")
    idle(window)
    monkeypatch.setattr(library, "ask_text", lambda *_: "Kitchen Table")
    info = next(info for info in window.library_page.sources if info.bucket == "My Garden")
    window.library_page._on_move(info)
    idle(window)
    assert DocumentStore().bucket_counts() == {"My Garden": 1, "kitchen-table": 3}


def test_library_menu_offers_the_original_only_if_there_is_one(
    window: KesselWindow, tmp_path: Path
) -> None:
    path = tmp_path / "a.txt"
    path.write_text("Hello")
    window.import_paths([path])
    idle(window)
    add_note(window, "A typed note")
    window.select_page("library")
    idle(window)
    menus = {
        info.source: [action.text() for action in window.library_page.menu(info).actions()]
        for info in window.library_page.sources
    }
    assert t("library.open_original") in menus.pop(str(path.resolve()))
    assert t("library.open_original") not in next(iter(menus.values()))


def _choose(monkeypatch: pytest.MonkeyPatch, action: str) -> None:
    def choose(dialog: SettingsDialog) -> int:
        dialog._request(action)
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec", choose)


def test_backup_and_restore_from_the_settings(
    window: KesselWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = str(tmp_path / "kessel.zip")
    monkeypatch.setattr(desktop.QFileDialog, "getSaveFileName", lambda *_: (path, ""))
    monkeypatch.setattr(desktop.QFileDialog, "getOpenFileName", lambda *_: (path, ""))
    add_note(window, "Precious thought")
    _choose(monkeypatch, "backup")
    window._open_settings()
    idle(window)
    _choose(monkeypatch, "clear")
    window._open_settings()
    idle(window)
    assert DocumentStore().count() == 0
    _choose(monkeypatch, "restore")
    window._open_settings()
    idle(window)
    assert [chunk.content for chunk in DocumentStore().export()[0]] == ["Precious thought"]


def test_watched_folder_is_followed(window: KesselWindow, tmp_path: Path) -> None:
    folder = tmp_path / "notes"
    folder.mkdir()
    (folder / "a.txt").write_text("First")
    idle(window)
    wait(lambda: window._ready)
    window.watch_folder(str(folder))
    idle(window)
    assert DocumentStore().count() == 1

    (folder / "sub").mkdir()
    (folder / "sub" / "b.txt").write_text("Second")
    window.watch_folder(str(folder / "sub"))  # Already covered.
    assert get_settings().watched_folders == [str(folder)]
    window.sync_folders()
    idle(window)
    assert DocumentStore().count() == 2

    window.watch_folder(str(tmp_path))  # Takes the place of the folder inside.
    assert get_settings().watched_folders == [str(tmp_path)]
    idle(window)

    # Clearing must not be undone by the next look into the folder.
    window._clear()
    idle(window)
    window.sync_folders()
    idle(window)
    assert DocumentStore().count() == 0
    assert (folder / "a.txt").exists()


def test_lasting_problem_in_a_watched_folder_is_reported_once(
    window: KesselWindow, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*_: object, **__: object) -> list[list[float]]:
        raise RuntimeError("Ollama is not running")

    monkeypatch.setattr(FakeEmbedder, "embed_documents", fail)
    toasts: list[str] = []
    monkeypatch.setattr(window, "show_toast", lambda message, **_: toasts.append(message))
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "a.txt").write_text("First")
    wait(lambda: window._ready)
    window.watch_folder(str(tmp_path / "notes"))
    idle(window)
    window.sync_folders()
    idle(window)
    assert toasts == ["Ollama is not running"]


def test_every_page_survives_a_theme_change(window: KesselWindow) -> None:
    add_note(window, "Hello")
    for page in ("add", "search", "topics", "map", "library", "chat"):
        window.select_page(page)
        idle(window)
        window._apply_theme(not window._dark)
        idle(window)


def test_title_bar_follows_the_chosen_theme(
    window: KesselWindow, monkeypatch: pytest.MonkeyPatch
) -> None:
    schemes: list[str] = []
    monkeypatch.setattr(desktop, "_set_window_scheme", schemes.append)
    for _ in range(3):
        window._cycle_theme()
        assert schemes[-1] == window._theme_mode
    assert sorted(schemes) == ["dark", "light", "system"]


def test_sidebar_works_with_mouse_and_screen_reader(window: KesselWindow) -> None:
    window._nav_buttons["library"].click()
    assert window._page == "library"
    button = window._nav_buttons["topics"]
    actions = QAccessible.queryAccessibleInterface(button).actionInterface()
    actions.doAction(actions.toggleAction())
    assert window._page == "topics"
    actions.doAction(actions.toggleAction())  # The current page stays selected.
    checked = [page for page, button in window._nav_buttons.items() if button.isChecked()]
    assert checked == ["topics"] == [window._page]
    idle(window)
