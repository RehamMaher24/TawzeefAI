from __future__ import annotations

import math
import re
from typing import Any

from sqlalchemy import select

from app.models import JobRole, KnowledgeDocument

from .embeddings import MultilingualE5Embeddings
from .types import Evidence, RetrievalResult

RESTRICTED_REASON = "This information is restricted to authorized HR workflows."
NOT_FOUND_REASON = "I could not find reliable information in the approved knowledge base. Please contact HR."


def _settings(settings: Any | None) -> Any:
    if settings is not None:
        return settings
    from app.core.config import get_settings

    return get_settings()


def _active_document_ids(db: Any | None, *, doc_type: str, job_id: str | None = None, allow_demo: bool = True) -> set[str] | None:
    if db is None:
        return None
    conditions = [KnowledgeDocument.doc_type == doc_type, KnowledgeDocument.active.is_(True), KnowledgeDocument.index_status == "indexed"]
    if not allow_demo:
        conditions.append(KnowledgeDocument.is_demo.is_(False))
    if job_id is not None:
        job = db.get(JobRole, job_id)
        if job is None or not job.is_open:
            return set()
        conditions.append(KnowledgeDocument.job_id == job_id)
    rows = db.execute(select(KnowledgeDocument.id).where(*conditions)).all()
    return {str(row[0]) for row in rows}


def _where(doc_type: str, ids: set[str] | None, *, job_id: str | None = None) -> dict[str, Any]:
    terms: list[dict[str, Any]] = [{"doc_type": doc_type}]
    if ids is not None:
        terms.append({"document_id": {"$in": list(ids)}})
    if job_id is not None:
        terms.append({"job_id": job_id})
    return terms[0] if len(terms) == 1 else {"$and": terms}


def _evidence_from_result(result: dict[str, Any], *, min_score: float) -> list[Evidence]:
    ids = (result.get("ids") or [[]])[0]
    docs = (result.get("documents") or [[]])[0]
    metas = (result.get("metadatas") or [[]])[0]
    distances = (result.get("distances") or [[]])[0]
    found: list[Evidence] = []
    for index, chunk_id in enumerate(ids):
        metadata = metas[index] or {}
        score = max(0.0, min(1.0, 1.0 - float(distances[index]))) if index < len(distances) and distances[index] is not None else 0.0
        if score < min_score:
            continue
        found.append(
            Evidence(
                document_id=str(metadata.get("document_id", "")),
                title=str(metadata.get("title", metadata.get("source_name", "Untitled"))),
                section=str(metadata.get("section", "Document")),
                version=int(metadata.get("version", 1)),
                source_uri=str(metadata.get("source_uri", "")),
                chunk_id=str(chunk_id),
                text=str(docs[index] if index < len(docs) else ""),
                score=score,
                is_demo=bool(metadata.get("is_demo", False)),
                doc_type=metadata.get("doc_type", "policy"),
                job_id=metadata.get("job_id"),
                department=metadata.get("department"),
                role_title=metadata.get("role") or metadata.get("job_title"),
            )
        )
    return found


def _cosine(left: list[float], right: list[float]) -> float:
    denominator = math.sqrt(sum(value * value for value in left)) * math.sqrt(sum(value * value for value in right))
    return sum(a * b for a, b in zip(left, right, strict=True)) / denominator if denominator else 0.0


def _mmr(evidence: list[Evidence], query_vector: list[float], embedding: Any, limit: int) -> list[Evidence]:
    if len(evidence) <= limit:
        return evidence
    try:
        vectors = embedding.embed_documents([item.text for item in evidence])
    except Exception:
        return evidence[:limit]
    remaining = set(range(len(evidence)))
    chosen: list[int] = []
    lambda_value = 0.7
    while remaining and len(chosen) < limit:
        best = max(
            remaining,
            key=lambda index: lambda_value * evidence[index].score
            - (1 - lambda_value) * max((_cosine(vectors[index], vectors[other]) for other in chosen), default=0.0),
        )
        chosen.append(best)
        remaining.remove(best)
    return [evidence[index] for index in chosen]


class KnowledgeRetriever:
    def __init__(self, *, store: Any | None = None, embedding: Any | None = None, settings: Any | None = None):
        self.settings = _settings(settings)
        self.embedding = embedding or MultilingualE5Embeddings(self.settings.embedding_model, self.settings.embedding_cache_dir)
        if store is None:
            from .vector_store import ChromaVectorStore

            store = ChromaVectorStore(self.settings, embedding=self.embedding)
        self.store = store

    def _retrieve(self, question: str, *, doc_type: str, db: Any | None, job_id: str | None = None) -> RetrievalResult:
        if not question or not question.strip():
            return RetrievalResult((), False, reason=NOT_FOUND_REASON)
        if re.search(r"\b(?:password|api key|private key|access token|candidate scores?|another candidate)\b|\b(?:my|his|her|their)\s+(?:current\s+)?salary\b|\b\w+['’]s\s+salary\b|كلمة مرور|راتبي", question, flags=re.IGNORECASE):
            return RetrievalResult((), False, reason=RESTRICTED_REASON)
        active_ids = _active_document_ids(db, doc_type=doc_type, job_id=job_id, allow_demo=getattr(self.settings, "rag_allow_demo", True))
        if active_ids is not None and not active_ids:
            return RetrievalResult((), False, reason=NOT_FOUND_REASON)
        query_vector = self.embedding.embed_query(question)
        candidate_k = min(max(int(self.settings.rag_top_k) * 3, int(self.settings.rag_top_k)), 50)
        raw = self.store.query(query_vector, where=_where(doc_type, active_ids, job_id=job_id), top_k=candidate_k)
        evidence = _evidence_from_result(raw, min_score=self.settings.rag_min_score)
        if not getattr(self.settings, "rag_allow_demo", True):
            evidence = [item for item in evidence if not item.is_demo]
        evidence = _mmr(evidence, query_vector, self.embedding, int(self.settings.rag_top_k))
        if not evidence:
            return RetrievalResult((), False, reason=NOT_FOUND_REASON)
        return RetrievalResult(tuple(evidence), True, is_demo=any(item.is_demo for item in evidence))

    def retrieve_policy(self, question: str, *, db: Any | None = None) -> RetrievalResult:
        return self._retrieve(question, doc_type="policy", db=db)

    def retrieve_job_description(self, question: str, *, job_id: str, db: Any | None = None) -> RetrievalResult:
        if not job_id:
            return RetrievalResult((), False, reason="A specific job role is required.")
        return self._retrieve(question, doc_type="job_description", db=db, job_id=job_id)


def retrieve_policy(question: str, *, db: Any | None = None, retriever: KnowledgeRetriever | None = None) -> RetrievalResult:
    return (retriever or KnowledgeRetriever()).retrieve_policy(question, db=db)


def retrieve_job_description(question: str, *, job_id: str, db: Any | None = None, retriever: KnowledgeRetriever | None = None) -> RetrievalResult:
    return (retriever or KnowledgeRetriever()).retrieve_job_description(question, job_id=job_id, db=db)
