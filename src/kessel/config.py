"""Configuration and paths for Kessel.

Precedence, highest first: ``KESSEL_*`` environment variables, ``config.toml``, defaults.
"""

from __future__ import annotations

import contextlib
import os
import sys
import tomllib
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from kessel.i18n import set_language, system_language

DEFAULT_CONFIG_DIR = Path.home() / ".kessel"
DEFAULT_DATA_DIR = DEFAULT_CONFIG_DIR / "data"
DEFAULT_CONFIG_PATH = DEFAULT_CONFIG_DIR / "config.toml"

DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_EMBEDDING_MODEL = "embeddinggemma"
DEFAULT_CHAT_MODEL = "qwen3.5:4b"
DEFAULT_VISION_MODEL = "qwen3.5:4b"

# (section, key) in config.toml -> settings field.
_FILE_KEYS: dict[tuple[str | None, str], str] = {
    (None, "data_dir"): "data_dir",
    ("ollama", "ollama_url"): "ollama_url",
    ("ollama", "embedding_model"): "embedding_model",
    ("ollama", "chat_model"): "chat_model",
    ("ollama", "vision_model"): "vision_model",
    ("chunking", "chunk_size"): "chunk_size",
    ("chunking", "chunk_overlap"): "chunk_overlap",
    ("search", "top_k"): "search_top_k",
    ("ui", "language"): "language",
}

_DEFAULT_CONFIG = f"""\
# Kessel configuration
# Uncomment a line to override the default.

# data_dir = "~/.kessel/data"

[ollama]
# ollama_url = "{DEFAULT_OLLAMA_URL}"
# embedding_model = "{DEFAULT_EMBEDDING_MODEL}"
# chat_model = "{DEFAULT_CHAT_MODEL}"
# vision_model = "{DEFAULT_VISION_MODEL}"

[chunking]
# chunk_size = 800
# chunk_overlap = 100

[search]
# top_k = 10

[ui]
# language = "en"
"""


class Settings(BaseSettings):
    """Application settings."""

    model_config = SettingsConfigDict(env_prefix="KESSEL_", extra="ignore")

    data_dir: Path = DEFAULT_DATA_DIR

    ollama_url: str = DEFAULT_OLLAMA_URL
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    chat_model: str = DEFAULT_CHAT_MODEL
    vision_model: str = DEFAULT_VISION_MODEL

    chunk_size: int = 800
    chunk_overlap: int = 100

    search_top_k: int = 10

    language: str = ""

    def model_post_init(self, __context: Any) -> None:
        """Expand ~ and fall back to the system language."""
        self.data_dir = Path(str(self.data_dir)).expanduser()
        if not self.language:
            self.language = system_language()

    @property
    def chroma_dir(self) -> Path:
        """Directory of the ChromaDB vector store."""
        return self.data_dir / "chroma"

    @property
    def config_path(self) -> Path:
        """Path of the central config.toml."""
        return DEFAULT_CONFIG_PATH

    def ensure_dirs(self) -> None:
        """Create the data directories, readable by the current user only."""
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            self.data_dir.chmod(0o700)


def _escape_toml_string(value: str) -> str:
    """Escape a string for safe inclusion in a TOML double-quoted literal."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")


def _write_private(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with contextlib.suppress(OSError):
        path.parent.chmod(0o700)
    path.write_text(content, encoding="utf-8")


def _read_config_file(path: Path) -> dict[str, Any]:
    """Return the settings found in config.toml; a broken file never blocks startup."""
    try:
        with path.open("rb") as handle:
            raw = tomllib.load(handle)
    except FileNotFoundError:
        return {}
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"Kessel: ignoring unreadable {path}: {exc}", file=sys.stderr)
        return {}

    values: dict[str, Any] = {}
    for (section, key), field in _FILE_KEYS.items():
        table = raw if section is None else raw.get(section)
        if isinstance(table, dict) and key in table:
            values[field] = table[key]
    return values


def load_settings() -> Settings:
    """Build settings from defaults, config.toml and the environment."""
    if not DEFAULT_CONFIG_PATH.exists():
        with contextlib.suppress(OSError):
            _write_private(DEFAULT_CONFIG_PATH, _DEFAULT_CONFIG)

    file_values = {
        field: value
        for field, value in _read_config_file(DEFAULT_CONFIG_PATH).items()
        if f"KESSEL_{field.upper()}" not in os.environ
    }
    try:
        return Settings(**file_values)
    except ValidationError as exc:
        print(f"Kessel: ignoring invalid values in {DEFAULT_CONFIG_PATH}: {exc}", file=sys.stderr)
        return Settings()


def save_config(settings: Settings) -> None:
    """Persist the given settings to config.toml."""
    text = _escape_toml_string
    _write_private(
        DEFAULT_CONFIG_PATH,
        "# Kessel configuration\n"
        f'data_dir = "{text(str(settings.data_dir))}"\n\n'
        "[ollama]\n"
        f'ollama_url = "{text(settings.ollama_url)}"\n'
        f'embedding_model = "{text(settings.embedding_model)}"\n'
        f'chat_model = "{text(settings.chat_model)}"\n'
        f'vision_model = "{text(settings.vision_model)}"\n\n'
        "[chunking]\n"
        f"chunk_size = {settings.chunk_size}\n"
        f"chunk_overlap = {settings.chunk_overlap}\n\n"
        "[search]\n"
        f"top_k = {settings.search_top_k}\n\n"
        "[ui]\n"
        f'language = "{text(settings.language)}"\n',
    )


_settings: Settings | None = None


def get_settings() -> Settings:
    """Return the lazily loaded application settings."""
    global _settings
    if _settings is None:
        _settings = load_settings()
        _settings.ensure_dirs()
        set_language(_settings.language)
    return _settings


def reset_settings() -> None:
    """Drop the cached settings so the next access reloads them."""
    global _settings
    _settings = None
