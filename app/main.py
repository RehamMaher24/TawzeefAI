import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.config import get_settings
from app.core.database import get_engine
from app.core.middleware import RequestProtectionMiddleware


@asynccontextmanager
async def lifespan(_app):
    settings = get_settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    settings.embedding_cache_dir.mkdir(parents=True, exist_ok=True)
    yield
    get_engine().dispose()


def create_app() -> FastAPI:
    settings = get_settings()
    application = FastAPI(
        title="TawzeefAI — Team 1 Services", version="1.0.0",
        description="Role-separated recruitment services and source-grounded HR policy retrieval.",
        openapi_url="/api/v1/openapi.json", docs_url="/api/v1/docs", redoc_url="/api/v1/redoc",
        lifespan=lifespan,
    )
    application.add_middleware(RequestProtectionMiddleware)
    application.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"], expose_headers=["X-Request-ID"],
    )

    from app.api import (
        agent,
        applications,
        audit,
        auth,
        chat,
        jobs,
        knowledge,
        metrics,
        resumes,
        scheduling,
    )

    for module in (auth, jobs, applications, scheduling, audit, knowledge, chat, resumes, metrics, agent):
        application.include_router(module.router, prefix="/api/v1")

    @application.get("/health", tags=["Health"])
    @application.get("/health/live", tags=["Health"])
    def live():
        return {"status": "ok", "service": "tawzeefai-api", "version": "1.0.0"}

    @application.get("/health/ready", tags=["Health"])
    def ready():
        try:
            with get_engine().connect() as connection:
                connection.execute(text("SELECT 1"))
            if settings.chroma_host:
                with httpx.Client(timeout=3, trust_env=False) as client:
                    response = client.get(
                        f"http://{settings.chroma_host}:{settings.chroma_port}/api/v2/heartbeat"
                    )
                    response.raise_for_status()
            else:
                settings.chroma_path.mkdir(parents=True, exist_ok=True)
            return {"status": "ready", "database": "ok", "chroma": "ok"}
        except (SQLAlchemyError, httpx.HTTPError, OSError):
            return JSONResponse(status_code=503, content={"status": "not_ready"})

    @application.exception_handler(IntegrityError)
    async def integrity_error(_request: Request, _exc: IntegrityError):
        return JSONResponse(status_code=409, content={"detail": "The change conflicts with an existing record."})

    @application.exception_handler(SQLAlchemyError)
    async def database_error(request: Request, exc: SQLAlchemyError):
        logging.getLogger("tawzeefai.errors").error(
            "database_failure request_id=%s error_type=%s",
            getattr(request.state, "request_id", "unknown"), type(exc).__name__,
        )
        return JSONResponse(status_code=503, content={"detail": "The data service is unavailable. Please try again."})

    @application.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logging.getLogger("tawzeefai.errors").error(
            "request_failure request_id=%s error_type=%s",
            getattr(request.state, "request_id", "unknown"), type(exc).__name__,
        )
        return JSONResponse(status_code=500, content={
            "detail": "The request could not be completed. Contact HR if the problem continues.",
            "request_id": getattr(request.state, "request_id", "unknown"),
        })

    return application


app = create_app()