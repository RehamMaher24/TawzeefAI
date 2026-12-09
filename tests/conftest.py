import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("JWT_SECRET", "test-only-not-a-deployment-secret-" + "x" * 32)
os.environ.setdefault("DATABASE_URL", "sqlite://")
os.environ.setdefault("RATE_LIMIT_PER_MINUTE", "10000")
os.environ.setdefault("LOGIN_RATE_LIMIT_PER_MINUTE", "10000")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "false")

from app.core.config import get_settings
from app.core.database import Base, get_db


@pytest.fixture
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("CHROMA_PATH", str(tmp_path / "chroma"))
    get_settings.cache_clear()
    import app.models  # noqa: F401

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        yield session
    engine.dispose()
    get_settings.cache_clear()


@pytest.fixture
def client(db):
    from app.main import create_app

    application = create_app()

    def override_db():
        try:
            yield db
        finally:
            db.rollback()

    application.dependency_overrides[get_db] = override_db
    with TestClient(application, raise_server_exceptions=False) as test_client:
        yield test_client


@pytest.fixture
def users(db):
    from app.core.security import hash_password
    from app.models import User

    result = {}
    for role in ["candidate", "employee", "hr_recruiter", "hr_manager"]:
        user = User(email=f"{role}@example.test", password_hash=hash_password("Test-password-2026!"), role=role)
        db.add(user)
        db.flush()
        result[role] = user
    second = User(email="second@example.test", password_hash=hash_password("Test-password-2026!"), role="candidate")
    db.add(second)
    db.commit()
    result["other_candidate"] = second
    return result


@pytest.fixture
def auth_headers(client, users):
    result = {}
    for role, user in users.items():
        response = client.post("/api/v1/auth/token", data={"username": user.email, "password": "Test-password-2026!"})
        assert response.status_code == 200, response.text
        result[role] = {"Authorization": "Bearer " + response.json()["access_token"]}
    return result


@pytest.fixture
def offline_agent(monkeypatch):
    """Run the agent on its built-in demo data (no database, no embedding model).

    The agent uses the real Team 1 RAG / backend by default. Tests that only check the agent's
    logic switch the flags to the offline demo data with this fixture.
    """
    from app.agents.config import settings as agent_settings

    for flag in ("USE_MOCK_RAG", "USE_MOCK_SCHEDULING", "USE_MOCK_BACKEND"):
        monkeypatch.setattr(agent_settings, flag, True)
