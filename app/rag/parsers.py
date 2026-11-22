from __future__ import annotations

import io
import zipfile
from pathlib import Path
from typing import BinaryIO

from .types import ParsedDocument

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".md", ".markdown", ".txt"}
DEFAULT_MAX_EXPANDED_BYTES = 25 * 1024 * 1024


class DocumentParseError(ValueError):
    """A user-facing, non-fatal parsing error."""


def _read_limited(stream: BinaryIO, limit: int) -> bytes:
    if limit <= 0:
        raise DocumentParseError("The configured file limit must be positive.")
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise DocumentParseError(f"File exceeds the {limit} byte upload limit.")
    return data


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "cp1256", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise DocumentParseError("Text file encoding is not supported.")


def _sections_from_markdown(text: str) -> tuple[tuple[str, str], ...]:
    sections: list[tuple[str, str]] = []
    heading = "Document"
    body: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("#"):
            if "\n".join(body).strip():
                sections.append((heading, "\n".join(body).strip()))
            heading = stripped.lstrip("#").strip() or "Document"
            body = []
        else:
            body.append(line)
    if "\n".join(body).strip():
        sections.append((heading, "\n".join(body).strip()))
    return tuple(sections) or (("Document", text.strip()),)


def _parse_pdf(data: bytes) -> ParsedDocument:
    try:
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data), strict=False)
        pages: list[str] = []
        for number, page in enumerate(reader.pages, start=1):
            page_text = (page.extract_text() or "").strip()
            if page_text:
                pages.append(f"Page {number}\n{page_text}")
    except Exception as exc:  # pypdf raises several format-specific exceptions
        raise DocumentParseError(f"Could not read PDF: {exc}") from exc
    text = "\n\n".join(pages).strip()
    if not text:
        raise DocumentParseError("PDF contains no extractable text.")
    return ParsedDocument(text, "document.pdf", "application/pdf", tuple((f"Page {i + 1}", p) for i, p in enumerate(pages)))


def _parse_docx(data: bytes, max_expanded_bytes: int) -> ParsedDocument:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            total = 0
            for info in archive.infolist():
                total += max(0, info.file_size)
                if total > max_expanded_bytes:
                    raise DocumentParseError(
                        f"DOCX expanded content exceeds the {max_expanded_bytes} byte limit."
                    )
            try:
                from docx import Document
            except ImportError as exc:
                raise DocumentParseError("DOCX support is not installed.") from exc
            document = Document(io.BytesIO(data))
            paragraphs = [p.text.strip() for p in document.paragraphs if p.text.strip()]
            if not paragraphs:
                raise DocumentParseError("DOCX contains no extractable text.")
            text = "\n".join(paragraphs)
            return ParsedDocument(text, "document.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", _sections_from_markdown(text))
    except DocumentParseError:
        raise
    except zipfile.BadZipFile as exc:
        raise DocumentParseError("DOCX is not a valid ZIP document.") from exc
    except Exception as exc:
        raise DocumentParseError(f"Could not read DOCX: {exc}") from exc


def parse_document(
    source: str | Path | bytes | BinaryIO,
    filename: str | None = None,
    *,
    max_bytes: int = 5 * 1024 * 1024,
    max_expanded_bytes: int = DEFAULT_MAX_EXPANDED_BYTES,
) -> ParsedDocument:
    """Parse a supported document while bounding both upload and archive expansion."""
    if isinstance(source, (str, Path)):
        path = Path(source)
        filename = filename or path.name
        try:
            with path.open("rb") as handle:
                data = _read_limited(handle, max_bytes)
        except OSError as exc:
            raise DocumentParseError(f"Could not read file: {exc}") from exc
    elif isinstance(source, bytes):
        if len(source) > max_bytes:
            raise DocumentParseError(f"File exceeds the {max_bytes} byte upload limit.")
        data = source
    else:
        filename = filename or getattr(source, "name", "document.txt")
        data = _read_limited(source, max_bytes)
    suffix = Path(filename or "document.txt").suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise DocumentParseError(f"Unsupported file type: {suffix or 'unknown'}.")
    if suffix == ".pdf":
        parsed = _parse_pdf(data)
    elif suffix == ".docx":
        parsed = _parse_docx(data, max_expanded_bytes)
    else:
        text = _decode_text(data).strip()
        if not text:
            raise DocumentParseError("Document is empty.")
        parsed = ParsedDocument(text, Path(filename or "document.txt").name, "text/plain", _sections_from_markdown(text))
    return ParsedDocument(parsed.text, Path(filename or parsed.source_name).name, parsed.media_type, parsed.sections)


def load_document(source: str | Path | bytes | BinaryIO, filename: str | None = None, **kwargs) -> ParsedDocument:
    """Compatibility alias for résumé/data callers that use a generic loader name."""
    return parse_document(source, filename, **kwargs)
