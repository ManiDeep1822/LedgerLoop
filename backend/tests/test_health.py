from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.core.database import get_session
from app.core.logging import redact_secrets
from app.main import create_app


def _health_client() -> TestClient:
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    app = create_app()
    app.dependency_overrides[get_session] = lambda: Session(engine)
    return TestClient(app)


def test_health_endpoint():
    client = _health_client()
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_system_status_endpoint():
    client = _health_client()
    response = client.get("/api/v1/system/status")
    assert response.status_code == 200
    data = response.json()
    assert data["database"]["status"] == "online"
    assert "memory" in data
    assert "model" in data


def test_secret_redaction():
    raw = "Authorization: Bearer super-secret-token gsk_abcdef1234567890"
    cleaned = redact_secrets(raw)
    assert "super-secret-token" not in cleaned
    assert "gsk_abcdef1234567890" not in cleaned
    assert "[REDACTED]" in cleaned
