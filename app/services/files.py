import hashlib
import io
import os
import zipfile
from pathlib import Path
from uuid import uuid4

from docx import Document
from fastapi import HTTPException, UploadFile
from pypdf import PdfReader

from app.core.config import get_settings


async def read_upload(upload: UploadFile) -> bytes:
    limit = get_settings().max_upload_bytes
    chunks = []
    size = 0
    while part := await upload.read(64 * 1024):
        size += len(part)
        if size > limit:
            raise HTTPException(413, "The file is too large. Upload a résumé under 5 MB.")
        chunks.append(part)
    if not chunks:
        raise HTTPException(422, "The file is empty. Please upload a readable PDF or DOCX résumé.")
    return b"".join(chunks)


def read_resume_text(data: bytes, name: str) -> tuple[str, str]:
    suffix = Path(name).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(415, "Only PDF and DOCX résumés are accepted.")
    try:
        if suffix == ".pdf":
            if not data.startswith(b"%PDF-"):
                raise ValueError("invalid PDF header")
            reader = PdfReader(io.BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise ValueError("encrypted document")
            if len(reader.pages) > 30:
                raise ValueError("too many pages")
            pieces = []
            expanded_size = 0
            for page in reader.pages:
                streams = page.get_contents()
                if streams:
                    expanded_size += len(streams.get_data())
                    if expanded_size > 20 * 1024 * 1024:
                        raise ValueError("expanded PDF exceeds limit")
                pieces.append(page.extract_text() or "")
            text = "\n".join(pieces)
            content_type = "application/pdf"
        else:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                entries = archive.infolist()
                if len(entries) > 1000 or sum(x.file_size for x in entries) > 20 * 1024 * 1024:
                    raise ValueError("expanded archive exceeds limit")
                if "word/document.xml" not in archive.namelist():
                    raise ValueError("not a Word document")
            document = Document(io.BytesIO(data))
            parts = [p.text for p in document.paragraphs]
            parts.extend(c.text for t in document.tables for r in t.rows for c in r.cells)
            text = "\n".join(parts)
            content_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    except Exception as exc:
        raise HTTPException(422, "This résumé could not be read. Upload an unencrypted PDF or DOCX file.") from exc
    text = text.strip()
    if len(text.split()) < 20 or len(text) > 200000:
        raise HTTPException(422, "The résumé has too little readable content. Upload a text-based résumé with your experience and skills.")
    return text, content_type


def write_private_file(data: bytes, suffix: str) -> tuple[Path, str]:
    root = get_settings().upload_dir.resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = root / f"{uuid4()}{suffix}"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return path, hashlib.sha256(data).hexdigest()


def resolve_private_path(storage_path: str) -> Path:
    root = get_settings().upload_dir.resolve()
    path = Path(storage_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise HTTPException(404, "The file is not available.")
    return path
