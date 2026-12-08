import io

from docx import Document

from app.models import JobRole, KnowledgeDocument
from app.rag.retrieval import NOT_FOUND_REASON, KnowledgeRetriever
from app.rag.vector_store import VectorStoreError
from tests.rag_helpers import FakeEmbedding, FakeStore, settings


def fake_index(monkeypatch, store=None):
    store = store or FakeStore()
    monkeypatch.setattr("app.rag.ingestion.ChromaVectorStore", lambda *a, **kw: store)
    monkeypatch.setattr("app.rag.ingestion.MultilingualE5Embeddings", lambda *a, **kw: FakeEmbedding())
    return store


def data(title="Test Handbook"):
    return {"title": title, "doc_type": "policy", "source_uri": "urn:test:handbook", "license": "test fixture"}


def test_document_docx_upload_and_content_update(db, client, users, auth_headers, monkeypatch):
    fake_index(monkeypatch)
    doc = Document()
    doc.add_paragraph("Employees should request vacation through their manager and record approved dates in their work calendar.")
    stream = io.BytesIO()
    doc.save(stream)
    response = client.post("/api/v1/knowledge/documents", headers=auth_headers["hr_manager"], data=data(), files={"file": ("policy.docx", stream.getvalue())})
    assert response.status_code == 201, response.text
    original = response.json()
    assert original["version"] == 1 and original["index_status"] == "indexed"
    record = db.get(KnowledgeDocument, original["id"])
    assert record.storage_path.endswith("policy.docx")
    response = client.put(f"/api/v1/knowledge/documents/{record.id}", headers=auth_headers["hr_manager"], data=data(), files={"file": ("policy.md", b"# Annual leave\nApproved vacation requests must be added to the shared work calendar.")})
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 2 and response.json()["id"] != original["id"]
    assert db.get(KnowledgeDocument, original["id"]).active is False
    assert sum(row.active for row in db.query(KnowledgeDocument).all()) == 1


def test_malformed_pdf_and_unknown_update_are_clear_errors(client, users, auth_headers, monkeypatch):
    fake_index(monkeypatch)
    response = client.post("/api/v1/knowledge/documents", headers=auth_headers["hr_manager"], data=data(), files={"file": ("policy.pdf", b"not a PDF")})
    assert response.status_code == 422
    response = client.put("/api/v1/knowledge/documents/00000000-0000-0000-0000-000000000001", headers=auth_headers["hr_manager"], data=data(), files={"file": ("policy.md", b"# Policy\nManager approval is required.")})
    assert response.status_code == 404


def test_only_managers_manage_documents(client, users, auth_headers):
    for role in ["candidate", "employee", "hr_recruiter"]:
        assert client.get("/api/v1/knowledge/documents", headers=auth_headers[role]).status_code == 403
        assert client.post("/api/v1/knowledge/documents", headers=auth_headers[role], data=data(), files={"file": ("policy.md", b"# Policy\nManager approval is required.")}).status_code == 403


def test_closed_job_is_not_retrieved(db, client, users, auth_headers):
    job = JobRole(title="Closed Backend Role", description="Private historical role.", is_open=False)
    db.add(job)
    db.commit()
    response = client.post("/api/v1/retrieval/jobs", headers=auth_headers["candidate"], json={"question": "What are the role requirements?", "job_id": job.id})
    assert response.status_code == 404
    assert "Private" not in response.text


def test_candidate_role_chat_uses_job_details_and_abstains_on_missing_salary(db, client, users, auth_headers, monkeypatch):
    private_policy = "INTERNAL_EMPLOYEE_POLICY_MARKER: employees request leave through HR."
    store = FakeStore(
        documents=[private_policy],
        metadatas=[{
            "document_id": "internal-policy",
            "title": "Employee Policy",
            "section": "Leave",
            "version": 1,
            "source_uri": "internal://policy",
            "doc_type": "policy",
            "is_demo": False,
        }],
    )
    retriever = KnowledgeRetriever(store=store, embedding=FakeEmbedding(), settings=settings())
    monkeypatch.setattr("app.api.chat.KnowledgeRetriever", lambda: retriever)
    monkeypatch.setattr("app.api.chat.get_settings", settings)
    job = JobRole(
        title="Backend Developer",
        description=(
            "[DEMO] Backend Developer\n"
            "Job Responsibilities:\n"
            "Develop microservices and REST APIs for the frontend.\n"
            "Translate business requirements into high-quality code.\n"
            "Minimum Qualifications:\n"
            "6+ years of backend development experience.\n"
            "Hands-on experience with Java and Spring Boot.\n"
        ),
        required_skills=["Java", "Spring Boot", "REST APIs"],
        experience_years=6,
        qualifications="See source description; HR must define structured requirements before screening.",
    )
    db.add(job)
    db.commit()

    skills = client.post(
        "/api/v1/retrieval/jobs",
        headers=auth_headers["candidate"],
        json={"question": "What are the key technical skills and qualifications required for this role?", "job_id": job.id},
    )
    assert skills.status_code == 200, skills.text
    assert skills.json()["supported"]
    assert "Java" in skills.json()["answer"] and "Spring Boot" in skills.json()["answer"]
    assert "6+ years" in skills.json()["answer"]
    assert "HR must define" not in skills.json()["answer"]
    assert private_policy not in skills.json()["answer"]

    responsibilities = client.post(
        "/api/v1/retrieval/jobs",
        headers=auth_headers["candidate"],
        json={"question": "What are the main responsibilities for this role?", "job_id": job.id},
    )
    assert responsibilities.status_code == 200, responsibilities.text
    assert "Develop microservices and REST APIs" in responsibilities.json()["answer"]
    assert private_policy not in responsibilities.json()["answer"]

    salary = client.post(
        "/api/v1/retrieval/jobs",
        headers=auth_headers["candidate"],
        json={"question": "What salary range does this role offer?", "job_id": job.id},
    )
    assert salary.status_code == 200, salary.text
    assert not salary.json()["supported"]
    assert salary.json()["answer"] == NOT_FOUND_REASON
    assert store.last_where is None

    demo_disabled_store = FakeStore()
    demo_disabled = KnowledgeRetriever(
        store=demo_disabled_store,
        embedding=FakeEmbedding(),
        settings=settings(rag_allow_demo=False),
    )
    monkeypatch.setattr("app.api.chat.KnowledgeRetriever", lambda: demo_disabled)
    demo_disabled_response = client.post(
        "/api/v1/retrieval/jobs",
        headers=auth_headers["candidate"],
        json={"question": "What are the required technical skills?", "job_id": job.id},
    )
    assert not demo_disabled_response.json()["supported"]
    assert demo_disabled_response.json()["answer"] == NOT_FOUND_REASON
    assert demo_disabled_store.last_where is None


def test_policy_outage_does_not_leak_exception(client, users, auth_headers, monkeypatch):
    def unavailable():
        raise VectorStoreError("internal secret URL")
    monkeypatch.setattr("app.api.chat.KnowledgeRetriever", unavailable)
    response = client.post("/api/v1/chat/policy", headers=auth_headers["employee"], json={"question": "What is vacation policy?"})
    assert response.status_code == 503
    assert "secret" not in response.text and "try again" in response.text


def test_failed_new_version_does_not_hide_old_policy(db, client, users, auth_headers, monkeypatch):
    store = fake_index(monkeypatch)
    response = client.post("/api/v1/knowledge/documents", headers=auth_headers["hr_manager"], data=data(), files={"file": ("policy.md", b"# Policy\nEmployees request leave through their manager.")})
    assert response.status_code == 201
    old_id = response.json()["id"]
    def fail(*a, **kw):
        raise RuntimeError("private-index-information")
    monkeypatch.setattr(store, "upsert", fail)
    response = client.put(f"/api/v1/knowledge/documents/{old_id}", headers=auth_headers["hr_manager"], data=data(), files={"file": ("policy.md", b"# Policy\nEmployees request leave at least two weeks before departure.")})
    assert response.status_code == 422
    assert db.get(KnowledgeDocument, old_id).active
    failed = db.query(KnowledgeDocument).filter(KnowledgeDocument.index_status == "failed").one()
    assert not failed.active and "private" not in failed.index_error


def test_delete_tombstone_survives_vector_outage(db, client, users, auth_headers, monkeypatch):
    fake_index(monkeypatch)
    response = client.post("/api/v1/knowledge/documents", headers=auth_headers["hr_manager"], data=data(), files={"file": ("policy.md", b"# Policy\nEmployees request leave through their manager.")})
    document_id = response.json()["id"]
    def unavailable(*a, **kw):
        raise VectorStoreError("server offline")
    monkeypatch.setattr("app.rag.ingestion.ChromaVectorStore", unavailable)
    response = client.delete(f"/api/v1/knowledge/documents/{document_id}", headers=auth_headers["hr_manager"])
    assert response.status_code == 204
    record = db.get(KnowledgeDocument, document_id)
    assert not record.active and record.index_status == "deleted"


def test_source_links_cannot_contain_script_urls(client, users, auth_headers):
    metadata = data()
    metadata["source_uri"] = "javascript:alert(1)"
    response = client.post("/api/v1/knowledge/documents", headers=auth_headers["hr_manager"], data=metadata, files={"file": ("policy.md", b"# Policy\nEmployees request leave through their manager.")})
    assert response.status_code == 422


def test_valid_pdf_is_parsed_as_pdf_not_binary_text(db, client, users, auth_headers, monkeypatch):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    fake_index(monkeypatch)
    writer = PdfWriter()
    page = writer.add_blank_page(width=612, height=792)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 72 700 Td (Employees request vacation through their manager.) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    stream = io.BytesIO()
    writer.write(stream)
    response = client.post("/api/v1/knowledge/documents", headers=auth_headers["hr_manager"], data=data("PDF Handbook"), files={"file": ("handbook.pdf", stream.getvalue())})
    assert response.status_code == 201, response.text
    assert db.get(KnowledgeDocument, response.json()["id"]).storage_path.endswith("handbook.pdf")
