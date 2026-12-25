"""Shared fixtures: every test gets its own empty Kessel and never talks to Ollama."""

import os
import re
from collections.abc import Callable, Iterator, Sequence
from hashlib import sha256
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from kessel import config, desktop, theme, worker
from kessel.desktop import KesselWindow
from kessel.embeddings import EmbeddingProfile
from kessel.i18n import set_language
from kessel.models import DocumentChunk
from kessel.store import DocumentStore
from tests.window import wait

_DIMENSIONS = 256


class FakeEmbedder:
    """Turn texts into word-count vectors, so shared words mean similar vectors."""

    profile = EmbeddingProfile(topic_similarity=0.5, relevance_range=(0.0, 1.0))

    def __init__(self, model: str = "fake") -> None:
        self.signature = f"{model}|1"

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * _DIMENSIONS
        for word in re.findall(r"\w+", text.lower()):
            vector[int(sha256(word.encode()).hexdigest(), 16) % _DIMENSIONS] += 1.0
        return vector if any(vector) else [1.0] * _DIMENSIONS

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    def embed_documents(
        self, chunks: Sequence[DocumentChunk], progress: Callable[[int, int], None] | None = None
    ) -> list[list[float]]:
        if progress is not None:
            progress(len(chunks), len(chunks))
        return [self._vector(chunk.content) for chunk in chunks]


@pytest.fixture(autouse=True)
def isolated_kessel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """Point config and data to a temporary folder and clear all overrides."""
    for name in list(os.environ):
        if name.startswith("KESSEL_"):
            monkeypatch.delenv(name)
    home = tmp_path / "kessel-home"
    monkeypatch.setattr(config, "DEFAULT_CONFIG_PATH", home / "config.toml")
    monkeypatch.setenv("KESSEL_DATA_DIR", str(home / "data"))
    monkeypatch.setenv("KESSEL_LANGUAGE", "en")
    # Nothing listens here, so a test that forgets a fake fails instead of using real models.
    monkeypatch.setenv("KESSEL_OLLAMA_URL", "http://127.0.0.1:9")
    config.reset_settings()
    config.get_settings()
    yield home
    config.reset_settings()
    set_language("en")


@pytest.fixture
def store() -> DocumentStore:
    return DocumentStore()


@pytest.fixture
def embedder() -> FakeEmbedder:
    return FakeEmbedder()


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
    monkeypatch.setattr(worker, "list_models", lambda: ["gemma4:e4b"])
    monkeypatch.setattr(QMessageBox, "question", lambda *_, **__: QMessageBox.StandardButton.Yes)
    window = KesselWindow()
    window.show()
    yield window
    wait(lambda: not window._workers)
    window.close()
    window.deleteLater()
    qt_app.processEvents()
