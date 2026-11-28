from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

DocumentType = Literal["policy", "job_description", "hire_pattern"]


@dataclass(frozen=True)
class ParsedDocument:
    text: str
    source_name: str
    media_type: str
    sections: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class TextChunk:
    chunk_id: str
    text: str
    section: str
    ordinal: int
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Evidence:
    document_id: str
    title: str
    section: str
    version: int
    source_uri: str
    chunk_id: str
    text: str
    score: float
    is_demo: bool
    doc_type: DocumentType
    job_id: str | None = None
    department: str | None = None
    role_title: str | None = None


@dataclass(frozen=True)
class RetrievalResult:
    evidence: tuple[Evidence, ...]
    supported: bool
    reason: str | None = None
    clarification: str | None = None
    is_demo: bool = False

    @property
    def sources(self) -> list[dict[str, Any]]:
        return [
            {
                "document_id": item.document_id,
                "title": item.title,
                "section": item.section,
                "version": item.version,
                "source_uri": item.source_uri,
                "chunk_id": item.chunk_id,
                "text": item.text,
                "score": item.score,
                "is_demo": item.is_demo,
            }
            for item in self.evidence
        ]
