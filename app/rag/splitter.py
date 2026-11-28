import hashlib

from langchain_text_splitters import RecursiveCharacterTextSplitter

from .types import ParsedDocument, TextChunk


def split_document(
    document: ParsedDocument, *, document_id: str, version: int, doc_type: str,
    chunk_size: int = 420, chunk_overlap: int = 60, job_id: str | None = None,
    is_demo: bool = False, department: str | None = None,
    role_title: str | None = None,
) -> list[TextChunk]:
    if chunk_size <= 0 or chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_size must be positive and overlap must be smaller than chunk_size")
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size, chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", "؟ ", " ", ""], add_start_index=True,
    )
    results = []
    for section, content in document.sections or (("Document", document.text),):
        for piece in splitter.create_documents([content]):
            text = piece.page_content.strip()
            if not text:
                continue
            digest = hashlib.sha256(f"{document_id}:{version}:{len(results)}:{text}".encode()).hexdigest()[:16]
            metadata = {"document_id": document_id, "version": version, "doc_type": doc_type,
                        "section": section, "is_demo": is_demo}
            if job_id is not None:
                metadata["job_id"] = job_id
            if department:
                metadata["department"] = department
            if role_title:
                metadata["role"] = role_title
                metadata["job_title"] = role_title
            results.append(TextChunk(f"{document_id}:v{version}:{digest}", text, section, len(results), metadata))
    return results
