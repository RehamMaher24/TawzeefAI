from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models import Application, ResumeFile, User
from app.schemas.common import ResumeListResponse, ResumeTextResponse, ResumeUploadResponse
from app.services.audit import record_event
from app.services.files import (
    read_resume_text,
    read_upload,
    resolve_private_path,
    write_private_file,
)

router = APIRouter(tags=["Résumés"])
HR_ROLES = {"hr_recruiter", "hr_manager"}


def check_application_access(application: Application | None, user: User):
    if application is None:
        raise HTTPException(404, "Application not found.")
    if user.role not in HR_ROLES and not (user.role == "candidate" and application.candidate_id == user.id):
        raise HTTPException(404, "Application not found.")


@router.post("/applications/{application_id}/resume", response_model=ResumeUploadResponse, status_code=201)
async def upload_resume(
    application_id: str, file: UploadFile = File(...),
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    application = db.get(Application, application_id)
    check_application_access(application, user)
    if application.status in {"rejected", "withdrawn", "offered", "hired"}:
        raise HTTPException(409, "This application no longer accepts résumé uploads.")
    original_name = Path((file.filename or "resume").replace("\\", "/")).name[:200]
    data = await read_upload(file)
    text, content_type = read_resume_text(data, original_name)
    stored_path, digest = write_private_file(data, Path(original_name).suffix.lower())
    try:
        resume = ResumeFile(
            application_id=application.id, candidate_id=application.candidate_id,
            original_name=original_name, content_type=content_type, storage_path=str(stored_path),
            content_hash=digest, extracted_text=text, parse_status="needs_review",
        )
        db.add(resume)
        application.resume_path = str(stored_path)
        db.flush()
        record_event(db, user.id, "resume.uploaded", "resume", resume.id, {
            "application_id": application.id, "content_hash": digest,
            "parse_status": "needs_review",
        })
        db.commit()
    except Exception:
        db.rollback()
        stored_path.unlink(missing_ok=True)
        raise
    return {"id": resume.id, "application_id": application.id, "filename": original_name,
            "parse_status": resume.parse_status,
            "message": "Résumé received. The screening workflow will validate skills and experience before scoring."}


@router.get("/applications/{application_id}/resumes", response_model=list[ResumeListResponse])
def list_resumes(application_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    application = db.get(Application, application_id)
    check_application_access(application, user)
    rows = db.scalars(
        select(ResumeFile)
        .where(ResumeFile.application_id == application_id)
        .order_by(ResumeFile.created_at.desc(), ResumeFile.id.desc())
    ).all()
    return [{"id": row.id, "filename": row.original_name, "parse_status": row.parse_status,
             "created_at": row.created_at} for row in rows]


@router.get("/resumes/{resume_id}/download")
def download_resume(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    resume = db.get(ResumeFile, resume_id)
    if resume is None:
        raise HTTPException(404, "Résumé not found.")
    check_application_access(db.get(Application, resume.application_id), user)
    path = resolve_private_path(resume.storage_path)
    record_event(db, user.id, "resume.downloaded", "resume", resume.id, {})
    db.commit()
    return FileResponse(path, filename=resume.original_name, media_type=resume.content_type)


@router.get("/resumes/{resume_id}/text", response_model=ResumeTextResponse)
def resume_text(resume_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role not in HR_ROLES:
        raise HTTPException(403, "Only HR staff can access screening input.")
    resume = db.get(ResumeFile, resume_id)
    if resume is None:
        raise HTTPException(404, "Résumé not found.")
    record_event(db, user.id, "resume.text_accessed", "resume", resume.id, {})
    db.commit()
    return {"id": resume.id, "application_id": resume.application_id,
            "text": resume.extracted_text, "parse_status": resume.parse_status,
            "warning": "Unstructured text includes personal details. The scoring tool must remove irrelevant attributes."}
