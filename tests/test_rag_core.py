from __future__ import annotations

import io
import zipfile

import pytest

from app.rag.answers import extractive_answer
from app.rag.embeddings import MultilingualE5Embeddings
from app.rag.parsers import DocumentParseError, parse_document
from app.rag.retrieval import KnowledgeRetriever, _where
from app.rag.splitter import split_document
from app.rag.types import ParsedDocument
from tests.rag_helpers import FakeEmbedding, FakeStore, settings


def test_parse_text_and_sections():
    parsed = parse_document(b"# Leave\nAnnual leave is approved by HR.\n# Remote\nWork remotely with approval.", filename="policy.md")
    assert parsed.sections[0][0] == "Leave"
    assert "Annual leave" in parsed.sections[0][1]


def test_unsupported_and_upload_bounds_fail_cleanly():
    with pytest.raises(DocumentParseError, match="Unsupported"):
        parse_document(b"x", filename="policy.exe")
    with pytest.raises(DocumentParseError, match="upload limit"):
        parse_document(b"12345", filename="a.txt", max_bytes=4)


def test_docx_expansion_is_bounded_before_library_parse():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("word/document.xml", b"x" * 100)
    with pytest.raises(DocumentParseError, match="expanded"):
        parse_document(buffer.getvalue(), filename="bad.docx", max_expanded_bytes=10)


def test_section_splitter_preserves_section_and_deterministic_ids():
    parsed = ParsedDocument("one", "a.md", "text/markdown", (("Leave", "Annual leave is approved."),))
    first = split_document(parsed, document_id="doc", version=1, doc_type="policy")
    second = split_document(parsed, document_id="doc", version=1, doc_type="policy")
    assert first[0].section == "Leave"
    assert first[0].chunk_id == second[0].chunk_id
    assert first[0].metadata["doc_type"] == "policy"


def test_retrieval_has_doc_type_and_exact_job_filters():
    assert _where("job_description", {"a"}, job_id="role-1") == {"$and": [{"doc_type": "job_description"}, {"document_id": {"$in": ["a"]}}, {"job_id": "role-1"}]}
    store = FakeStore()
    result = KnowledgeRetriever(store=store, embedding=FakeEmbedding(), settings=settings()).retrieve_policy("leave")
    assert result.supported
    assert result.evidence[0].document_id == "doc-1"
    assert store.last_where == {"doc_type": "policy"}


def test_retrieval_abstains_on_weak_evidence():
    store = FakeStore(distances=[0.9])
    result = KnowledgeRetriever(store=store, embedding=FakeEmbedding(), settings=settings(rag_min_score=0.5)).retrieve_policy("unrelated")
    assert not result.supported
    assert "could not find" in result.reason.lower()
    assert extractive_answer(result)


def test_job_retrieval_discards_policy_evidence():
    store = FakeStore(
        documents=["Internal employee policy must not be shown to candidates."],
        metadatas=[{
            "document_id": "policy-1",
            "title": "Employee Policy",
            "section": "Leave",
            "version": 1,
            "source_uri": "internal://policy",
            "doc_type": "policy",
            "is_demo": False,
            "job_id": "role-1",
        }],
    )
    result = KnowledgeRetriever(store=store, embedding=FakeEmbedding(), settings=settings()).retrieve_job_description(
        "Where is this role based?", job_id="role-1"
    )

    assert store.last_where == {"$and": [{"doc_type": "job_description"}, {"job_id": "role-1"}]}
    assert not result.supported
    assert "Internal employee policy" not in extractive_answer(result)


def test_e5_prefixes_are_applied_only_to_e5_models(monkeypatch):
    adapter = MultilingualE5Embeddings("intfloat/multilingual-e5-small")
    seen = []

    class Model:
        def embed(self, texts):
            seen.extend(texts)
            return [[1.0, 0.0] for _ in texts]

    monkeypatch.setattr(adapter, "_model", Model())
    adapter.embed_documents(["passage"])
    adapter.embed_query("question")
    assert seen == ["passage: passage", "query: question"]
