import json

from fastapi.testclient import TestClient
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, SQLModel, create_engine

from app.api.routes.exceptions import get_groq_adapter, get_hindsight_adapter
from app.api.routes.memory import get_hindsight_adapter as get_memory_hindsight_adapter
from app.core.config import Settings
from app.core.database import get_session
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.main import create_app
from app.services.seed import seed_demo_data
from tests.test_memory import FakeHindsightClient
from tests.test_resolver import FakeGroqClient


def _make_test_client():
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
            "rationale": "Consistent with verified vendor precedent.",
            "cited_memory_ids": ["mem-real-001"],
            "evidence_status": "limited_evidence",
            "compliance_flags": [],
            "requires_human_review": True,
        }
    )
    fake_groq = GroqAdapter(
        Settings(groq_api_key="test"), client=FakeGroqClient([payload, payload])
    )

    def override_session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_hindsight_adapter] = lambda: fake_hindsight
    app.dependency_overrides[get_memory_hindsight_adapter] = lambda: fake_hindsight
    app.dependency_overrides[get_groq_adapter] = lambda: fake_groq
    client = TestClient(app)
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "priya.nair@acmedist.local", "password": "DemoPass123!"},
    )
    assert login_res.status_code == 200
    csrf = client.cookies.get("ll_csrf_token", "")
    client.headers.update({"X-CSRF-Token": csrf})
    return client


def test_exceptions_list_detail_propose_decision_and_conflict():
    client = _make_test_client()

    # 1. List operational exceptions
    res = client.get("/api/v1/exceptions")
    assert res.status_code == 200
    data = res.json()
    assert data["total"] == 32
    assert len(data["items"]) == 15

    # 2. Detail for EXC-201
    detail = client.get("/api/v1/exceptions/EXC-201")
    assert detail.status_code == 200
    assert detail.json()["case"]["id"] == "EXC-201"
    assert detail.json()["case"]["version"] == 1

    # 3. Propose with memory ON
    prop = client.post(
        "/api/v1/exceptions/EXC-201/propose",
        json={"memory_mode": "on", "expected_version": 1},
    )
    assert prop.status_code == 200
    prop_data = prop.json()
    assert prop_data["final_action"] == "recommend_approve"
    assert prop_data["cited_memory_ids_json"] == ["mem-real-001"]

    # 4. Submit human decision atomically
    dec = client.post(
        "/api/v1/exceptions/EXC-201/decision",
        headers={"Idempotency-Key": "idem-test-201"},
        json={
            "proposal_id": prop_data["id"],
            "action": "recommend_approve",
            "reason": "Verified 1.8% rounding tolerance for Sri Sai Traders.",
            "expected_version": 1,
        },
    )
    assert dec.status_code == 200
    dec_data = dec.json()
    assert dec_data["case_status"] == "resolved"
    assert dec_data["case_version"] == 2
    assert dec_data["memory_operation"]["status"] == "processing"

    # 5. Poll memory operation -> synchronized
    op_id = dec_data["memory_operation"]["id"]
    poll = client.get(f"/api/v1/memory/operations/{op_id}")
    assert poll.status_code == 200
    assert poll.json()["status"] == "synchronized"

    # 6. Duplicate idempotency key returns same decision cleanly
    dup = client.post(
        "/api/v1/exceptions/EXC-201/decision",
        headers={"Idempotency-Key": "idem-test-201"},
        json={
            "proposal_id": prop_data["id"],
            "action": "recommend_approve",
            "reason": "Verified 1.8% rounding tolerance for Sri Sai Traders.",
            "expected_version": 1,
        },
    )
    assert dup.status_code == 200
    assert dup.json()["decision"]["id"] == dec_data["decision"]["id"]

    # 7. Stale version returns 409 CASE_VERSION_CONFLICT
    stale = client.post(
        "/api/v1/exceptions/EXC-201/decision",
        headers={"Idempotency-Key": "idem-test-201-stale"},
        json={
            "proposal_id": prop_data["id"],
            "action": "hold",
            "reason": "Trying with stale version",
            "expected_version": 1,
        },
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "CASE_VERSION_CONFLICT"


def test_demo_reset_disabled_by_default():
    client = _make_test_client()
    res = client.post("/api/v1/demo/reset")
    assert res.status_code == 403
    assert res.json()["error"]["code"] in {"DEMO_RESET_DISABLED", "FORBIDDEN"}
