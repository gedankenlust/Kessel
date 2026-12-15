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
    save_config(get_settings().model_copy(update={"data_dir": data_dir}))
    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("KESSEL_DATA_DIR")
        assert load_settings().data_dir == data_dir
