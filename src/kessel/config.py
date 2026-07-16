"""Konfiguration und Pfade für Kessel."""

from __future__ import annotations

import contextlib
import os
import tomllib
from pathlib import Path
from typing import Any

from pydantic_settings import BaseSettings, SettingsConfigDict

from kessel.i18n import set_language

DEFAULT_CONFIG_DIR = Path.home() / ".kessel"
DEFAULT_DATA_DIR = DEFAULT_CONFIG_DIR / "data"
DEFAULT_CONFIG_PATH = DEFAULT_CONFIG_DIR / "config.toml"

_ENV_KEY_MAP: dict[str, str] = {
    "data_dir": "KESSEL_DATA_DIR",
    "ollama_url": "KESSEL_OLLAMA_URL",
    "embedding_model": "KESSEL_EMBEDDING_MODEL",
    "chat_model": "KESSEL_CHAT_MODEL",
    "chunk_size": "KESSEL_CHUNK_SIZE",
    "chunk_overlap": "KESSEL_CHUNK_OVERLAP",
    "search_top_k": "KESSEL_SEARCH_TOP_K",
    "vision_model": "KESSEL_VISION_MODEL",
}

_DEFAULTS: dict[str, Any] = {
    "data_dir": DEFAULT_DATA_DIR,
    "ollama_url": "http://localhost:11434",
    "embedding_model": "nomic-embed-text",
    "chat_model": "llama3.2",
    "chunk_size": 512,
    "chunk_overlap": 50,
    "search_top_k": 10,
    "vision_model": "llava",
}


class Settings(BaseSettings):
    """Anwendungskonfiguration mit sinnvollen Defaults."""

    model_config = SettingsConfigDict(
        env_prefix="KESSEL_",
        extra="ignore",
    )

    # Pfade
    data_dir: Path = DEFAULT_DATA_DIR

    def model_post_init(self, __context: Any) -> None:
        """Expand ~ in data_dir after pydantic has built the object."""
        self.data_dir = Path(str(self.data_dir)).expanduser()

    # Ollama
    ollama_url: str = "http://localhost:11434"
    embedding_model: str = "nomic-embed-text"
    chat_model: str = "llama3.2"
    vision_model: str = "llava"

    # Chunking
    chunk_size: int = 512
    chunk_overlap: int = 50

    # Suche
    search_top_k: int = 10

    @property
    def chroma_dir(self) -> Path:
        """Pfad zum ChromaDB-Datenverzeichnis."""
        return self.data_dir / "chroma"

    @property
    def blobs_dir(self) -> Path:
        """Pfad zum Blob-Speicher für Originalinhalten."""
        return self.data_dir / "blobs"

    @property
    def config_path(self) -> Path:
        """Pfad zur zentralen config.toml."""
        return DEFAULT_CONFIG_PATH

    def ensure_dirs(self) -> None:
        """Erstellt benötigte Verzeichnisse, falls sie fehlen."""
        self.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)
        self.blobs_dir.mkdir(parents=True, exist_ok=True)
        # Harden already-existing directories as well (Unix-only).
        with contextlib.suppress(OSError):
            self.data_dir.chmod(0o700)


def _escape_toml_string(value: str) -> str:
    """Escape a string for safe inclusion in a TOML double-quoted literal."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")


def _write_default_config(path: Path) -> None:
    """Schreibt eine Standard-config.toml, falls keine existiert."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with contextlib.suppress(OSError):
        path.parent.chmod(0o700)
    content = (
        "# Kessel configuration\n"
        "# This file lives in ~/.kessel/config.toml\n\n"
        f'data_dir = "{DEFAULT_DATA_DIR}"\n\n'
        "[ollama]\n"
        'ollama_url = "http://localhost:11434"\n'
        'embedding_model = "nomic-embed-text"\n'
        'chat_model = "llama3.2"\n'
        'vision_model = "llava"\n\n'
        "[chunking]\n"
        "chunk_size = 512\n"
        "chunk_overlap = 50\n\n"
        "[search]\n"
        "top_k = 10\n\n"
        "[ui]\n"
        'language = "en"\n'
    )
    path.write_text(content, encoding="utf-8")


def _flatten_config(config: dict[str, Any], prefix: str = "") -> dict[str, Any]:
    """Flatten nested config dicts (e.g. [ollama] -> ollama_url)."""
    flat: dict[str, Any] = {}
    for key, value in config.items():
        full_key = f"{prefix}{key}" if not prefix else f"{prefix}_{key}"
        if isinstance(value, dict):
            flat.update(_flatten_config(value, full_key))
        else:
            flat[full_key] = value
    return flat


def load_config() -> str | None:
    """Load ~/.kessel/config.toml values into environment variables.

    Returns the configured UI language (default: "en").
    """
    if not DEFAULT_CONFIG_PATH.exists():
        _write_default_config(DEFAULT_CONFIG_PATH)

    with DEFAULT_CONFIG_PATH.open("rb") as f:
        config = tomllib.load(f)

    flat = _flatten_config(config)
    for py_key, env_key in _ENV_KEY_MAP.items():
        value = flat.get(py_key)
        if value is not None:
            if py_key == "data_dir":
                value = str(Path(str(value)).expanduser())
            os.environ[env_key] = str(value)

    language = flat.get("ui_language", "en")
    if language:
        set_language(str(language))
    return str(language) if language else "en"


def save_config(settings: Settings, language: str = "en") -> None:
    """Persist current settings to ~/.kessel/config.toml."""
    DEFAULT_CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with contextlib.suppress(OSError):
        DEFAULT_CONFIG_PATH.parent.chmod(0o700)
    data_dir = str(Path(str(settings.data_dir)).expanduser())
    lines = [
        "# Kessel configuration\n",
        f'data_dir = "{_escape_toml_string(data_dir)}"\n\n',
        "[ollama]\n",
        f'ollama_url = "{_escape_toml_string(settings.ollama_url)}"\n',
        f'embedding_model = "{_escape_toml_string(settings.embedding_model)}"\n',
        f'chat_model = "{_escape_toml_string(settings.chat_model)}"\n',
        f'vision_model = "{_escape_toml_string(settings.vision_model)}"\n\n',
        "[chunking]\n",
        f"chunk_size = {settings.chunk_size}\n",
        f"chunk_overlap = {settings.chunk_overlap}\n\n",
        "[search]\n",
        f"top_k = {settings.search_top_k}\n\n",
        "[ui]\n",
        f'language = "{_escape_toml_string(language)}"\n',
    ]
    DEFAULT_CONFIG_PATH.write_text("".join(lines), encoding="utf-8")


# Globale, lazy Initialisierung der Settings
_settings: Settings | None = None


def get_settings() -> Settings:
    """Liefert die Anwendungskonfiguration."""
    global _settings
    if _settings is None:
        load_config()
        _settings = Settings()
        _settings.ensure_dirs()
    return _settings


def reset_settings() -> None:
    """Setzt die Settings zurück (nützlich für Tests)."""
    global _settings
    _settings = None
