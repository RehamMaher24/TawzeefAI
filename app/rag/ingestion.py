import hashlib
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import select, text

from app.core.config import get_settings
from app.models import JobRole, KnowledgeDocument, User
from app.services.audit import record_event

from .embeddings import MultilingualE5Embeddings
from .parsers import parse_document
from .splitter import split_document
from .vector_store import ChromaVectorStore


class IngestionError(RuntimeError):
    pass


def _verify_manager(db, actor_id):
    user = db.get(User, str(actor_id))
    if user is None or not user.is_active or user.role != "hr_manager":
        raise IngestionError("Knowledge changes require an active HR manager.")


def _read_source(source, max_bytes):
    if isinstance(source, (str, Path)):
        path = Path(source)
        try:
            with path.open("rb") as handle:
                data = handle.read(max_bytes + 1)
        except OSError as exc:
            raise IngestionError("The document could not be read.") from exc
        filename = path.name
    elif isinstance(source, bytes):
        data, filename = source, "document.txt"
    else:
        filename = Path(getattr(source, "name", "document.txt")).name
        data = source.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise IngestionError("The document exceeds the configured upload limit.")
    return data, filename


def ingest_document(
    db, source, *, title: str, doc_type: str, source_uri: str, license: str,
    created_by: str, filename: str | None = None, job_id: str | None = None,
    department: str | None = None, is_demo: bool = False, settings: Any = None,
    store: Any = None, embedding: Any = None,
):
    settings = settings or get_settings()
    _verify_manager(db, created_by)
    if doc_type not in {"policy", "job_description", "hire_pattern"}:
        raise IngestionError("Document type must be policy, job_description or hire_pattern.")
    if not title.strip() or len(title) > 255:
        raise IngestionError("A document title of at most 255 characters is required.")
    if doc_type == "job_description" and (not job_id or db.get(JobRole, job_id) is None):
        raise IngestionError("Job descriptions require an existing exact job role.")
    if doc_type != "job_description" and job_id:
        raise IngestionError("Only job descriptions may be linked to a job role.")
    title = title.strip()
    if db.get_bind().dialect.name == "postgresql":
        key = int.from_bytes(hashlib.sha256(f"{title}\0{doc_type}\0{job_id or ''}".encode()).digest()[:8], "big", signed=True)
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": key})
    raw, detected_name = _read_source(source, settings.max_upload_bytes)
    parsed = parse_document(raw, filename or detected_name, max_bytes=settings.max_upload_bytes)
    existing = db.scalars(select(KnowledgeDocument).where(
        KnowledgeDocument.title == title, KnowledgeDocument.doc_type == doc_type,
        KnowledgeDocument.job_id == job_id,
    ).order_by(KnowledgeDocument.version.desc()).with_for_update()).all()
    digest = hashlib.sha256(raw).hexdigest()
    if existing:
        latest = existing[0]
        if (latest.active and latest.content_hash == digest and latest.is_demo == is_demo and
                latest.source_uri == source_uri and latest.license == license and latest.department == department):
            return latest
    version = max((row.version for row in existing), default=0) + 1
    document_id = str(uuid4())
    upload_dir = Path(settings.upload_dir).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    storage_path = upload_dir / f"{document_id}-{version}-{Path(parsed.source_name).name}"
    with storage_path.open("xb") as handle:
        handle.write(raw)
    storage_path.chmod(0o600)
    values = dict(id=document_id, title=title, doc_type=doc_type, job_id=job_id,
                  department=department, source_uri=source_uri, license=license,
                  is_demo=is_demo, active=False, version=version, content_hash=digest,
                  storage_path=str(storage_path), created_by=created_by,
                  index_status="indexing", index_error=None)
    vector_store = store
    try:
        record = KnowledgeDocument(**values)
        db.add(record)
        db.flush()
        embedder = embedding or MultilingualE5Embeddings(settings.embedding_model, settings.embedding_cache_dir)
        vector_store = store or ChromaVectorStore(settings, embedding=embedder)
        effective_department = department
        role_title = None
        if job_id:
            job = db.get(JobRole, job_id)
            if job:
                effective_department = effective_department or job.department
                role_title = job.title
        chunks = split_document(parsed, document_id=document_id, version=version,
                                doc_type=doc_type, job_id=job_id, is_demo=is_demo,
                                department=effective_department, role_title=role_title)
        if not chunks:
            raise IngestionError("The document contains no searchable passages.")
        for chunk in chunks:
            chunk.metadata.update(title=title, source_uri=source_uri, license=license)
        contextual_texts = [f"{title}. {chunk.section}. {chunk.text}" for chunk in chunks]
        vector_store.upsert(chunks, embedder.embed_documents(contextual_texts))
        for old in existing:
            old.active = False
        db.flush()
        record.active, record.index_status = True, "indexed"
        record_event(db, created_by, "knowledge_indexed", "knowledge_document", document_id,
                     {"version": version, "doc_type": doc_type, "content_hash": digest})
        db.commit()
    except Exception as exc:
        db.rollback()
        safe_error = f"{type(exc).__name__}: indexing failed"
        try:
            values.update(active=False, index_status="failed", index_error=safe_error)
            failed = KnowledgeDocument(**values)
            db.add(failed)
            record_event(db, created_by, "knowledge_index_failed", "knowledge_document", document_id,
                         {"version": version, "error_type": type(exc).__name__})
            db.commit()
        except Exception:
            db.rollback()
        if vector_store is not None:
            try:
                vector_store.delete_document(document_id)
            except Exception:
                pass
        storage_path.unlink(missing_ok=True)
        raise IngestionError(safe_error) from exc
    for old in existing:
        try:
            vector_store.delete_document(old.id)
        except Exception:
            pass
    return record


def remove_document(db, document_id, *, actor_id, settings=None, store=None):
    _verify_manager(db, actor_id)
    record = db.get(KnowledgeDocument, document_id)
    if record is None:
        raise IngestionError("Knowledge document was not found.")
    record.active, record.index_status = False, "deleted"
    record_event(db, actor_id, "knowledge_deleted", "knowledge_document", document_id, {})
    db.commit()
    try:
        vector_store = store or ChromaVectorStore(settings or get_settings())
        vector_store.delete_document(document_id)
    except Exception:
        record.index_error = "Vector cleanup pending"
        db.commit()
