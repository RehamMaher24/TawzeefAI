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
        model_name = getattr(self.settings, "embedding_model", "")
        if not isinstance(model_name, str) or not model_name.strip():
            raise VectorStoreError("EMBEDDING_MODEL must name a valid embedding model.")
        self.embedding_model = model_name.strip()
        try:
            options = ChromaSettings(anonymized_telemetry=False)
            if self.settings.chroma_host:
                host = str(self.settings.chroma_host).strip()
                if not host:
                    raise VectorStoreError("CHROMA_HOST cannot be empty.")
                self.client = chromadb.HttpClient(
                    host=host,
                    port=int(self.settings.chroma_port),
                    settings=options,
                )
            else:
                path = Path(self.settings.chroma_path)
                path.mkdir(parents=True, exist_ok=True)
                self.client = chromadb.PersistentClient(path=str(path), settings=options)
            self.collection = self.client.get_or_create_collection(
                name=self.settings.chroma_collection, embedding_function=None,
                metadata={"hnsw:space": "cosine", "embedding_model": self.embedding_model},
            )
            if (self.collection.metadata or {}).get("embedding_model") != self.embedding_model:
                raise VectorStoreError("The collection uses another embedding model. Select a new collection and reindex.")
        except VectorStoreError:
            raise
        except Exception as exc:
            raise VectorStoreError("The vector store is unavailable.") from exc

    def close(self):
        client = getattr(self, "client", None)
        if client is not None:
            client.close()
    def upsert(self, chunks, embeddings):
        if not chunks:
            return
        if len(chunks) != len(embeddings):
            raise VectorStoreError("Each document chunk must have one embedding.")
        try:
            metadatas = []
            for item in chunks:
                metadata = dict(item.metadata)
                for key in ("department", "role", "job_title"):
                    if metadata.get(key) is None:
                        metadata.pop(key, None)
                metadatas.append(metadata)
            self.collection.upsert(ids=[item.chunk_id for item in chunks], documents=[item.text for item in chunks],
                                   embeddings=embeddings, metadatas=metadatas)
        except Exception as exc:
            raise VectorStoreError("The document vectors could not be saved.") from exc

    def delete_document(self, document_id):
        if not document_id:
            raise VectorStoreError("A document ID is required.")
        try:
            self.collection.delete(where={"document_id": document_id})
        except Exception as exc:
            raise VectorStoreError("The document vectors could not be deleted.") from exc

    def delete_version(self, document_id, version):
        if not document_id or version is None:
            raise VectorStoreError("A document ID and version are required.")
        try:
            self.collection.delete(where={"$and": [{"document_id": document_id}, {"version": version}]})
        except Exception as exc:
            raise VectorStoreError("The document version vectors could not be deleted.") from exc

    def query(self, embedding, *, where, top_k):
        try:
            return self.collection.query(query_embeddings=[embedding], n_results=top_k,
                                         where=where, include=["documents", "metadatas", "distances"])
        except Exception as exc:
            raise VectorStoreError("The vector query could not be completed.") from exc
