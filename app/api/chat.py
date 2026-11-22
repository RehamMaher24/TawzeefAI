import hashlib
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_roles
from app.models import JobRole, User
from app.rag.answers import grounded_answer
from app.rag.embeddings import EmbeddingError
from app.rag.retrieval import KnowledgeRetriever
from app.rag.types import RetrievalResult
from app.rag.vector_store import VectorStoreError
from app.services.audit import record_event

router = APIRouter(tags=["Retrieval", "Employee Chat"])
Database = Annotated[Session, Depends(get_db)]
PolicyUser = Annotated[User, Depends(require_roles("employee", "hr_recruiter", "hr_manager"))]
JobUser = Annotated[User, Depends(require_roles("candidate", "employee", "hr_recruiter", "hr_manager"))]


class RetrievalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=4000)
    job_id: str | None = Field(default=None, max_length=36)


class SourceResponse(BaseModel):
    document_id: str
    title: str
    section: str
    text: str
    source_uri: str
    version: int
    score: float
    chunk_id: str
    is_demo: bool


class RetrievalResponse(BaseModel):
    answer: str
    sources: list[SourceResponse]
    supported: bool
    is_demo: bool
    reason: str | None = None


def _response(result: RetrievalResult, question: str):
    return RetrievalResponse(answer=grounded_answer(result, question, get_settings()),
                             sources=[SourceResponse(**item) for item in result.sources],
                             supported=result.supported, is_demo=result.is_demo,
                             reason=result.reason or result.clarification)


def _audit_query(db, user, request, response, kind):
    record_event(db, user.id, f"retrieval.{kind}", "user", user.id, {
        "question_hash": hashlib.sha256(request.question.encode()).hexdigest(),
        "supported": response.supported,
        "document_ids": [source.document_id for source in response.sources],
    })
    db.commit()
    return response


def _retrieve_policy(request, db, user):
    try:
        result = KnowledgeRetriever().retrieve_policy(request.question, db=db)
    except (EmbeddingError, VectorStoreError) as exc:
        raise HTTPException(503, "Policy retrieval is unavailable. Please try again or contact HR.") from exc
    return _audit_query(db, user, request, _response(result, request.question), "policy")


@router.post("/retrieval/policies", response_model=RetrievalResponse)
@router.post("/chat/policy", response_model=RetrievalResponse)
def policy_chat(request: RetrievalRequest, db: Database, user: PolicyUser):
    return _retrieve_policy(request, db, user)


@router.post("/retrieval/jobs", response_model=RetrievalResponse)
def retrieve_jobs(request: RetrievalRequest, db: Database, user: JobUser):
    job_id = request.job_id
    if not job_id:
        roles = db.scalars(select(JobRole).where(JobRole.is_open.is_(True))).all()
        matches = [role for role in roles if role.title.casefold() in request.question.casefold()]
        if len(matches) != 1:
            titles = ", ".join(role.title for role in matches[:5])
            message = f"Which open role do you mean: {titles}?" if matches else "Please specify the exact open job role ID."
            response = RetrievalResponse(answer=message, sources=[], supported=False, is_demo=False, reason=message)
            return _audit_query(db, user, request, response, "job")
        job_id = matches[0].id
    job = db.get(JobRole, job_id)
    if job is None or not job.is_open:
        raise HTTPException(404, "Open job role not found.")
    try:
        result = KnowledgeRetriever().retrieve_job_description(request.question, job_id=job_id, db=db)
    except (EmbeddingError, VectorStoreError) as exc:
        raise HTTPException(503, "Job retrieval is unavailable. Please try again later.") from exc
    return _audit_query(db, user, request, _response(result, request.question), "job")
