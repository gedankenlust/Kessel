"""Konfiguration und Pfade für Kessel."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Anwendungskonfiguration mit sinnvollen Defaults."""

    model_config = SettingsConfigDict(
        env_prefix="KESSEL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Pfade
    data_dir: Path = Path.home() / ".kessel" / "data"

    # Ollama
    ollama_url: str = "http://localhost:11434"
    embedding_model: str = "nomic-embed-text"
    chat_model: str = "llama3.2"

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
        """Pfad zum Blob-Speicher für Originalinhalte."""
        return self.data_dir / "blobs"

    def ensure_dirs(self) -> None:
        """Erstellt benötigte Verzeichnisse, falls sie fehlen."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)
        self.blobs_dir.mkdir(parents=True, exist_ok=True)


# Globale, lazy Initialisierung der Settings
_settings: Settings | None = None


def get_settings() -> Settings:
    """Liefert die Anwendungskonfiguration."""
    global _settings
    if _settings is None:
        _settings = Settings()
        _settings.ensure_dirs()
    return _settings


def reset_settings() -> None:
    """Setzt die Settings zurück (nützlich für Tests)."""
    global _settings
    _settings = None
