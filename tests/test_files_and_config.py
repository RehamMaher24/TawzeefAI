import io
import os

import pytest
from docx import Document
from fastapi import HTTPException
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from app.core.config import Settings, get_settings
from app.services.files import (
    read_resume_text,
    read_upload,
    resolve_private_path,
    write_private_file,
)


def test_config_requires_independent_secret():
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(jwt_secret="", _env_file=None)


def test_config_rejects_production_demo():
    with pytest.raises(ValidationError, match="RAG_ALLOW_DEMO"):
        Settings(environment="production", database_url="postgresql+psycopg://example", jwt_secret="z" * 64, _env_file=None)


def test_config_accepts_openai_key_for_optional_llm_mode():
    settings = Settings(
        database_url="sqlite://",
        jwt_secret="z" * 64,
        answer_mode="llm",
        openai_api_key="operator-provided-key",
        llm_model="operator-selected-model",
        _env_file=None,
    )
    assert settings.llm_api_key == "operator-provided-key"


@pytest.mark.parametrize("data,name,status", [(b"garbage", "cv.pdf", 422), (b"garbage", "cv.docx", 422), (b"text", "cv.exe", 415)])
def test_bad_resume_rejected(data, name, status):
    with pytest.raises(HTTPException) as failure:
        read_resume_text(data, name)
    assert failure.value.status_code == status


def test_docx_text_extraction_and_incomplete_content():
    document = Document()
    document.add_paragraph("Python developer with three years of experience building REST APIs using PostgreSQL, Docker and pytest. I maintain production services and work with teams on delivery and documentation.")
    data = io.BytesIO()
    document.save(data)
    text, mime = read_resume_text(data.getvalue(), "cv.docx")
    assert "PostgreSQL" in text and "wordprocessingml" in mime
    tiny = Document()
    tiny.add_paragraph("My CV")
    data = io.BytesIO()
    tiny.save(data)
    with pytest.raises(HTTPException, match="readable content"):
        read_resume_text(data.getvalue(), "cv.docx")


def test_file_names_and_permissions_are_private(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "private"))
    get_settings.cache_clear()
    path, digest = write_private_file(b"private-content", ".pdf")
    assert path.name.endswith(".pdf") and len(digest) == 64
    assert resolve_private_path(str(path)) == path
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
    outsider = tmp_path / "outside.pdf"
    outsider.write_bytes(b"content")
    with pytest.raises(HTTPException):
        resolve_private_path(str(outsider))
    get_settings.cache_clear()


def test_empty_and_oversized_uploads(monkeypatch):
    import asyncio

    monkeypatch.setenv("MAX_UPLOAD_BYTES", "1024")
    get_settings.cache_clear()
    for data, code in [(b"", 422), (b"x" * 1025, 413)]:
        with pytest.raises(HTTPException) as failure:
            asyncio.run(read_upload(UploadFile(io.BytesIO(data), filename="cv.pdf")))
        assert failure.value.status_code == code
    get_settings.cache_clear()
