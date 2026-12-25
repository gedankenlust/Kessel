"""Tests for settings, config.toml and environment overrides."""

from pathlib import Path

import pytest

from kessel.config import get_settings, load_settings, reset_settings, save_config


def test_saved_settings_survive_a_restart() -> None:
    changed = get_settings().model_copy(
        update={"chat_model": "gemma4:e4b", "embedding_model": "bge-m3", "chunk_size": 1200}
    )
    save_config(changed)
    reset_settings()

    settings = get_settings()
    assert settings.chat_model == "gemma4:e4b"
    assert settings.embedding_model == "bge-m3"
    assert settings.chunk_size == 1200


def test_environment_wins_over_the_config_file(monkeypatch: pytest.MonkeyPatch) -> None:
    save_config(get_settings().model_copy(update={"chat_model": "from-file"}))
    monkeypatch.setenv("KESSEL_CHAT_MODEL", "from-env")
    assert load_settings().chat_model == "from-env"


def test_first_start_creates_a_config_without_fixed_values(isolated_kessel: Path) -> None:
    lines = (isolated_kessel / "config.toml").read_text().splitlines()
    assert "[ollama]" in lines
    assert not [line for line in lines if "=" in line and not line.startswith("#")]


@pytest.mark.parametrize("content", ["this is not toml", "[chunking]\nchunk_size = 'many'\n"])
def test_broken_config_does_not_block_startup(isolated_kessel: Path, content: str) -> None:
    (isolated_kessel / "config.toml").write_text(content)
    assert load_settings().chunk_size == 800


def test_special_characters_in_paths_are_escaped(tmp_path: Path) -> None:
    data_dir = tmp_path / 'odd "name" \\ here'
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("KESSEL_DATA_DIR")
        save_config(get_settings().model_copy(update={"data_dir": data_dir}))
        assert load_settings().data_dir == data_dir


def test_environment_values_are_never_written_to_the_file(
    isolated_kessel: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_config(get_settings().model_copy(update={"chat_model": "from-file"}))
    monkeypatch.setenv("KESSEL_CHAT_MODEL", "from-env")
    save_config(load_settings().model_copy(update={"chunk_size": 1000}))
    monkeypatch.delenv("KESSEL_CHAT_MODEL")

    settings = load_settings()
    assert (settings.chat_model, settings.chunk_size) == ("from-file", 1000)
    # The address of the tests comes from the environment, too.
    assert "127.0.0.1" not in (isolated_kessel / "config.toml").read_text()


def test_failed_save_keeps_the_old_file(
    isolated_kessel: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_config(get_settings().model_copy(update={"chat_model": "old"}))

    def fail(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("kessel.config.os.replace", fail)
    with pytest.raises(OSError, match="disk full"):
        save_config(get_settings().model_copy(update={"chat_model": "new"}))
    assert load_settings().chat_model == "old"
    assert [path.name for path in isolated_kessel.glob("*config*")] == ["config.toml"]


def test_watched_folders_are_kept() -> None:
    folders = ["~/Notes", '/tmp/with "quotes", and ümlauts']
    save_config(get_settings().model_copy(update={"watched_folders": folders}))
    assert load_settings().watched_folders == folders
