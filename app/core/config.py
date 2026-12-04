from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    environment: str = "development"
    database_url: str = ""
    jwt_secret: str = ""
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "tawzeefai"
    jwt_audience: str = "tawzeefai-api"
    access_token_minutes: int = Field(default=30, ge=1, le=1440)
    cors_origins: list[str] = ["http://localhost:8501"]
    rate_limit_per_minute: int = Field(default=120, ge=1)
    login_rate_limit_per_minute: int = Field(default=10, ge=1)
    enable_registration: bool = True
    chroma_host: str | None = None
    chroma_port: int = 8000
    chroma_path: Path = Path(".runtime/chroma")
    chroma_collection: str = "tawzeefai_knowledge_v1"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    embedding_cache_dir: Path = Path(".runtime/models")
    rag_min_score: float = Field(default=0.55, ge=0, le=1)
    rag_top_k: int = Field(default=4, ge=1, le=10)
    rag_allow_demo: bool = True
    answer_mode: str = "extractive"
    openai_api_key: str = ""
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = ""
    llm_timeout_seconds: int = Field(default=15, ge=1, le=60)
    agent_workflows_enabled: bool = True
    data_dir: Path = Path("DATA")
    upload_dir: Path = Path(".runtime/uploads")
    max_upload_bytes: int = Field(default=5 * 1024 * 1024, ge=1024, le=20 * 1024 * 1024)

    @model_validator(mode="after")
    def validate_security(self):
        if not self.database_url or "change-me" in self.database_url.lower():
            raise ValueError("Set DATABASE_URL to your own PostgreSQL connection string.")
        if len(self.jwt_secret) < 32 or "change-me" in self.jwt_secret.lower():
            raise ValueError("Set JWT_SECRET to a random value of at least 32 characters.")
        if self.jwt_algorithm != "HS256":
            raise ValueError("This service supports HS256 only.")
        if self.answer_mode not in {"extractive", "llm"}:
            raise ValueError("ANSWER_MODE must be extractive or llm.")
        # OPENAI_API_KEY is the convenient name for OpenAI. LLM_API_KEY keeps
        # OpenAI-compatible providers possible without changing application code.
        if not self.llm_api_key and self.openai_api_key:
            self.llm_api_key = self.openai_api_key
        if self.answer_mode == "llm" and (not self.llm_api_key or not self.llm_model):
            raise ValueError("LLM mode needs OPENAI_API_KEY (or LLM_API_KEY) and LLM_MODEL.")
        if self.environment == "production":
            if self.database_url.startswith("sqlite"):
                raise ValueError("Production requires PostgreSQL.")
            if self.rag_allow_demo:
                raise ValueError("Set RAG_ALLOW_DEMO=false for production.")
            if any(not origin.startswith("https://") for origin in self.cors_origins):
                raise ValueError("Production CORS origins must use HTTPS.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
