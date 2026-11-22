from __future__ import annotations

from types import SimpleNamespace


def settings(**overrides):
    values = {
        "embedding_model": "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
        "embedding_cache_dir": ".runtime/test-models",
        "rag_top_k": 4,
        "rag_min_score": 0.5,
        "rag_allow_demo": True,
        "answer_mode": "extractive",
        "chroma_path": ".runtime/test-chroma",
        "chroma_host": None,
        "chroma_port": 8000,
        "chroma_collection": "test",
        "upload_dir": ".runtime/test-uploads",
        "max_upload_bytes": 1024 * 1024,
        "llm_api_key": "",
        "llm_model": "",
        "llm_base_url": "http://localhost:9999/v1",
        "llm_timeout_seconds": 1,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class FakeEmbedding:
    def embed_documents(self, texts):
        return [[float(len(text)), 1.0] for text in texts]

    def embed_query(self, text):
        return [float(len(text)), 1.0]


class FakeStore:
    def __init__(self, *, ids=None, documents=None, metadatas=None, distances=None):
        self.payload = {
            "ids": [ids or ["chunk-1"]],
            "documents": [documents or ["approved passage"]],
            "metadatas": [metadatas or [{"document_id": "doc-1", "title": "Policy", "section": "Leave", "version": 1, "source_uri": "demo://policy", "doc_type": "policy", "is_demo": True}]],
            "distances": [distances or [0.1]],
        }
        self.last_where = None

    def query(self, embedding, *, where, top_k):
        self.last_where = where
        return self.payload

    def upsert(self, chunks, embeddings):
        self.chunks = chunks
        self.embeddings = embeddings

    def delete_document(self, document_id):
        self.deleted = document_id
