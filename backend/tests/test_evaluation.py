import json

from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.api.routes.evaluation import get_groq_adapter as get_eval_groq
from app.api.routes.evaluation import get_hindsight_adapter as get_eval_hindsight
from app.core.config import Settings
from app.core.database import get_session
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.main import create_app
from app.services.seed import seed_demo_data
from tests.test_memory import FakeHindsightClient
from tests.test_resolver import FakeGroqClient


def test_evaluation_run_creates_isolated_metrics_and_results():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        seed_demo_data(session, seed=42)

    app = create_app()
    fake_hindsight = HindsightAdapter(Settings(), client=FakeHindsightClient())
    payload = json.dumps(
        {
            "action": "recommend_approve",
            "rationale": "Eval recommendation.",
            "cited_memory_ids": [],
            "evidence_status": "no_precedent",
            "compliance_flags": [],
            "requires_human_review": True,
        }
    )
    # 12 calls (6 cases * 2 modes)
    fake_groq = GroqAdapter(
        Settings(groq_api_key="test"), client=FakeGroqClient([payload] * 12)
    )

    def override_session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_eval_hindsight] = lambda: fake_hindsight
    app.dependency_overrides[get_eval_groq] = lambda: fake_groq

    client = TestClient(app)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "priya.nair@acmedist.local", "password": "DemoPass123!"},
    )
    assert login_res.status_code == 200
    client.headers.update({"X-CSRF-Token": client.cookies.get("ll_csrf_token", "")})
    res = client.post("/api/v1/evaluation/runs", json={"seed": 42, "max_cases": 6})
    assert res.status_code == 200
    run = res.json()
    assert run["status"] == "completed"
    assert run["bank_id"].startswith("ledgerloop-eval-")
    assert run["metrics_json"]["total_cases"] == 6
    assert len(run["metrics_json"]["round_metrics"]) == 3

    detail = client.get(f"/api/v1/evaluation/runs/{run['id']}")
    assert detail.status_code == 200
    assert len(detail.json()["results"]) == 6
