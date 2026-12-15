"""Tests for the command line."""

from pathlib import Path

import pytest
from typer.testing import CliRunner

from kessel import __version__, cli, rag, search
from kessel.store import DocumentStore
from tests.conftest import FakeEmbedder

runner = CliRunner()


@pytest.fixture(autouse=True)
def fake_models(monkeypatch: pytest.MonkeyPatch) -> None:
    for module in (cli, rag, search):
        monkeypatch.setattr(module, "EmbeddingClient", FakeEmbedder)


def _run(*args: str, code: int = 0) -> str:
    result = runner.invoke(cli.app, list(args))
    assert result.exit_code == code, result.output
    return " ".join(result.output.split())


def test_version() -> None:
    assert __version__ in _run("--version")


def test_import_search_and_reset(tmp_path: Path) -> None:
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "rent.md").write_text("The deposit is 2400 Euro.")
    (tmp_path / "docs" / "movie.mp4").write_bytes(b"x")
    assert "1 section saved" in _run("ingest", str(tmp_path / "docs"))
    assert "rent.md" in _run("search", "deposit")
    assert "1" in _run("buckets")
    _run("reset", "--force")
    assert DocumentStore().count() == 0


def test_chat_shows_sources_instead_of_internal_markers(monkeypatch: pytest.MonkeyPatch) -> None:
    _run("add", "The deposit is 2400 Euro.")
    answers = iter(["2400 Euro [K1].", '{"supported": true}'])
    monkeypatch.setattr(rag, "ask", lambda *_, **__: next(answers))
    output = _run("chat", "How high is the deposit?")
    assert "2400 Euro [1]" in output
    assert "<!--" not in output


def test_errors_are_readable(tmp_path: Path) -> None:
    (tmp_path / "x.xyz").write_text("x")
    assert "Traceback" not in _run("ingest", str(tmp_path / "x.xyz"), code=1)
    assert "Traceback" not in _run("ingest", "http://localhost/", code=1)
