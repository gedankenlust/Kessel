"""Configuration and paths for Kessel.

Precedence, highest first: ``KESSEL_*`` environment variables, ``config.toml``, defaults.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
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
    ("library", "watched_folders"): "watched_folders",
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

[library]
# watched_folders = ["~/Documents/Notes"]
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

    # Kept in step with the library while the desktop app runs.
    watched_folders: list[str] = []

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


def _toml_value(value: object) -> str:
    """Write a setting as TOML. JSON strings and lists of strings are valid TOML, too."""
    if isinstance(value, int):
        return str(value)
    return json.dumps(value if isinstance(value, list) else str(value), ensure_ascii=False)


def _write_private(path: Path, content: str) -> None:
    """Replace a file in one step, so a crash never leaves half of it behind."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with contextlib.suppress(OSError):
        path.parent.chmod(0o700)
    # A new temporary file is readable by the current user only.
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise


def _is_overridden(field: str) -> bool:
    return f"KESSEL_{field.upper()}" in os.environ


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
        if not _is_overridden(field)
    }
    try:
        return Settings(**file_values)
    except ValidationError as exc:
        print(f"Kessel: ignoring invalid values in {DEFAULT_CONFIG_PATH}: {exc}", file=sys.stderr)
        return Settings()


def save_config(settings: Settings) -> None:
    """Persist the given settings to config.toml.

    A value that comes from an environment variable applies to this run only. The file keeps
    what it said before.
    """
    stored = _read_config_file(DEFAULT_CONFIG_PATH)
    lines = ["# Kessel configuration"]
    current: str | None = None
    for (section, key), field in _FILE_KEYS.items():
        if section != current:
            lines += ["", f"[{section}]"]
            current = section
        if not _is_overridden(field):
            lines.append(f"{key} = {_toml_value(getattr(settings, field))}")
        elif field in stored:
            lines.append(f"{key} = {_toml_value(stored[field])}")
    _write_private(DEFAULT_CONFIG_PATH, "\n".join(lines) + "\n")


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
