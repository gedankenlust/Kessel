"""Datenmodelle für Kessel."""

from datetime import datetime
from hashlib import sha256

from pydantic import BaseModel, Field


class DocumentChunk(BaseModel):
    """Ein Chunk eines Dokuments mit Metadaten."""

    id: str = Field(description="Einzigartige ID aus Quelle + Chunk-Index")
    source: str = Field(description="Ursprüngliche Quelle, z. B. Dateipfad oder 'cli'")
    content: str = Field(description="Rohtext des Chunks")
    index: int = Field(description="Position des Chunks im Dokument")
    bucket: str | None = Field(default=None, description="Automatisch zugewiesener Bucket")
    created_at: datetime = Field(default_factory=datetime.utcnow)

    def compute_hash(self) -> str:
        """Berechnet einen Hash über Quelle, Index und Inhalt."""
        data = f"{self.source}:{self.index}:{self.content}".encode()
        return sha256(data).hexdigest()


class SearchResult(BaseModel):
    """Ergebnis einer Suche."""

    chunk: DocumentChunk
    distance: float = Field(description="Abstand zum Query-Embedding (kleiner = ähnlicher)")
    score: float = Field(
        default=0.0, description="Kombinierter Relevanz-Score (0-1, höher ist besser)"
    )
