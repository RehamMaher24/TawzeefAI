from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import require_roles
from app.models import KnowledgeDocument, User
from app.rag.ingestion import IngestionError, ingest_document, remove_document
from app.rag.parsers import DocumentParseError

router = APIRouter(prefix="/knowledge", tags=["Knowledge Management"])
Manager = Annotated[User, Depends(require_roles("hr_manager"))]
Database = Annotated[Session, Depends(get_db)]


class KnowledgeDocumentResponse(BaseModel):
    id: str
    title: str
    doc_type: str
    job_id: str | None = None
    department: str | None = None
    source_uri: str
    license: str
    is_demo: bool
    active: bool
    version: int
    content_hash: str
    index_status: str
    index_error: str | None = None


def _response(record: KnowledgeDocument) -> KnowledgeDocumentResponse:
    return KnowledgeDocumentResponse(**{name: getattr(record, name) for name in KnowledgeDocumentResponse.model_fields})


def _check_source(source_uri: str):
    parts = urlsplit(source_uri)
    if parts.scheme not in {"http", "https", "urn"} or parts.username or parts.password:
        raise HTTPException(422, "Source must be a public HTTP(S) URL or a document URN.")
    if parts.scheme in {"http", "https"} and not parts.netloc:
        raise HTTPException(422, "Source URL must include a host.")


async def _ingest(db, user, file, title, doc_type, source_uri, license, job_id, department, is_demo):
    _check_source(source_uri)
    settings = get_settings()
    payload = await file.read(settings.max_upload_bytes + 1)
    if len(payload) > settings.max_upload_bytes:
        raise HTTPException(413, "Document exceeds the configured upload limit.")
    try:
        record = ingest_document(
            db, payload, filename=Path((file.filename or "document.txt").replace("\\", "/")).name,
            title=title.strip(), doc_type=doc_type, source_uri=source_uri, license=license,
            created_by=user.id, job_id=job_id, department=department, is_demo=is_demo, settings=settings,
        )
        return _response(record)
    except DocumentParseError as exc:
        raise HTTPException(422, str(exc)) from exc
    except IngestionError as exc:
        raise HTTPException(422, "The document could not be indexed. Check its type, content and job role, then try again.") from exc


@router.get("/documents", response_model=list[KnowledgeDocumentResponse])
def list_documents(db: Database, user: Manager, limit: int = Query(default=100, ge=1, le=500), offset: int = Query(default=0, ge=0)):
    rows = db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc()).offset(offset).limit(limit)).all()
    return [_response(row) for row in rows]


@router.post("/documents", response_model=KnowledgeDocumentResponse, status_code=201)
async def upload_document(
    db: Database, user: Manager, file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=255), doc_type: str = Form(...),
    source_uri: str = Form(..., max_length=1024), license: str = Form("unknown", max_length=255),
    job_id: str | None = Form(None, max_length=36), department: str | None = Form(None, max_length=120),
    is_demo: bool = Form(False),
):
    return await _ingest(db, user, file, title, doc_type, source_uri, license, job_id, department, is_demo)


@router.put("/documents/{document_id}", response_model=KnowledgeDocumentResponse)
async def update_document(
    document_id: str, db: Database, user: Manager, file: UploadFile = File(...),
    title: str = Form(..., min_length=1, max_length=255), doc_type: str = Form(...),
    source_uri: str = Form(..., max_length=1024), license: str = Form("unknown", max_length=255),
    job_id: str | None = Form(None, max_length=36), department: str | None = Form(None, max_length=120),
    is_demo: bool = Form(False),
):
    original = db.get(KnowledgeDocument, document_id)
    if original is None:
        raise HTTPException(404, "Knowledge document not found.")
    if original.index_status == "deleted":
        raise HTTPException(409, "Create a new upload to restore a deleted document.")
    if (original.title, original.doc_type, original.job_id) != (title.strip(), doc_type, job_id):
        raise HTTPException(409, "An update must keep the document title, type and job identity. Upload a new document to change them.")
    return await _ingest(db, user, file, title, doc_type, source_uri, license, job_id, department, is_demo)


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: str, db: Database, user: Manager):
    try:
        remove_document(db, document_id, actor_id=user.id)
    except IngestionError as exc:
        raise HTTPException(404, "Knowledge document not found.") from exc
