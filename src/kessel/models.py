"""Data models for Kessel."""

from datetime import UTC, datetime

from pydantic import BaseModel, Field


class DocumentChunk(BaseModel):
    """One section of a stored document."""

    id: str = Field(description="Stable ID derived from source, index and content")
    source: str = Field(description="File path, URL or note identifier")
    content: str = Field(description="Raw text of the chunk")
    index: int = Field(description="Position of the chunk within its document")
    bucket: str | None = Field(default=None, description="Automatically assigned topic")
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class SourceInfo(BaseModel):
    """A stored document as listed in the library."""

    source: str
    chunks: int
    bucket: str
    created_at: str = ""


class SearchResult(BaseModel):
    """A ranked search hit."""

    chunk: DocumentChunk
    score: float = Field(default=0.0, description="Relevance from 0 to 1, higher is better")
