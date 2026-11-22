from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.core.config import get_settings


class VectorStoreError(RuntimeError):
    pass


class ChromaVectorStore:
    def __init__(self, settings: Any = None, *, embedding: Any = None):
        self.settings = settings or get_settings()
        self.embedding = embedding
        try:
            options = ChromaSettings(anonymized_telemetry=False)
            if self.settings.chroma_host:
                self.client = chromadb.HttpClient(host=self.settings.chroma_host, port=self.settings.chroma_port, settings=options)
            else:
                path = Path(self.settings.chroma_path)
                path.mkdir(parents=True, exist_ok=True)
                self.client = chromadb.PersistentClient(path=str(path), settings=options)
            self.collection = self.client.get_or_create_collection(
                name=self.settings.chroma_collection, embedding_function=None,
                metadata={"hnsw:space": "cosine", "embedding_model": self.settings.embedding_model},
            )
            if (self.collection.metadata or {}).get("embedding_model") != self.settings.embedding_model:
                raise VectorStoreError("The collection uses another embedding model. Select a new collection and reindex.")
        except VectorStoreError:
            raise
        except Exception as exc:
            raise VectorStoreError("The vector store is unavailable.") from exc

    def upsert(self, chunks, embeddings):
        if not chunks:
            return
        try:
            self.collection.upsert(ids=[item.chunk_id for item in chunks], documents=[item.text for item in chunks],
                                   embeddings=embeddings, metadatas=[item.metadata for item in chunks])
        except Exception as exc:
            raise VectorStoreError("The document vectors could not be saved.") from exc

    def delete_document(self, document_id):
        self.collection.delete(where={"document_id": document_id})

    def delete_version(self, document_id, version):
        self.collection.delete(where={"$and": [{"document_id": document_id}, {"version": version}]})

    def query(self, embedding, *, where, top_k):
        try:
            return self.collection.query(query_embeddings=[embedding], n_results=top_k,
                                         where=where, include=["documents", "metadatas", "distances"])
        except Exception as exc:
            raise VectorStoreError("The vector query could not be completed.") from exc
