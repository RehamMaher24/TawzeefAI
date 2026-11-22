from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from threading import Lock
from typing import Any

from langchain_core.embeddings import Embeddings

DEFAULT_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
_MODEL_LOCK = Lock()


class EmbeddingError(RuntimeError):
    pass


@lru_cache(maxsize=2)
def _load_model(model_name: str, cache_dir: str | None):
    from fastembed import TextEmbedding

    kwargs = {"model_name": model_name, "threads": 2}
    if cache_dir:
        kwargs["cache_dir"] = cache_dir
    return TextEmbedding(**kwargs)


class MultilingualE5Embeddings(Embeddings):
    """Local ONNX inference. First use downloads the configured model into the cache."""

    def __init__(self, model_name: str = DEFAULT_MODEL, cache_dir: str | Path | None = None):
        self.model_name = model_name
        self.cache_dir = str(cache_dir) if cache_dir else None
        self._model: Any = None

    def _load(self) -> Any:
        if self._model is None:
            try:
                with _MODEL_LOCK:
                    self._model = _load_model(self.model_name, self.cache_dir)
            except Exception as exc:
                raise EmbeddingError("The local embedding model could not be loaded.") from exc
        return self._model

    @staticmethod
    def _prefixed(texts: Iterable[str], prefix: str) -> list[str]:
        return [f"{prefix}{str(text).strip()}" for text in texts]

    def _prepare(self, texts: Iterable[str], *, query: bool) -> list[str]:
        if "e5" in self.model_name.casefold():
            return self._prefixed(texts, "query: " if query else "passage: ")
        return [str(text).strip() for text in texts]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._load().embed(self._prepare(texts, query=False))
        return [list(map(float, vector)) for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        if not text or not text.strip():
            raise ValueError("Query text cannot be empty")
        vector = next(iter(self._load().embed(self._prepare([text], query=True))))
        return list(map(float, vector))

    def __call__(self, input: list[str]) -> list[list[float]]:
        return self.embed_documents(input)
