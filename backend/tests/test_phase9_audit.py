import json
from datetime import UTC, datetime
from types import SimpleNamespace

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
from app.models.entities import (
    Decision,
    ExceptionCase,
    Invoice,
    MemoryOperation,
    Policy,
    Reviewer,
    Vendor,
)
from app.services.matcher import match_invoice_three_way
from app.services.memory import process_pending_memory_operations
from app.services.policy_gate import RetrievedEvidenceItem, apply_policy_gate
from app.services.seed import seed_demo_data
from tests.test_memory import FakeHindsightClient
from tests.test_resolver import FakeGroqClient


class ErrorGroqClient:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **_kwargs):
        raise self._exc


def test_groq_timeout_and_rate_limit_detection():
    timeout_adapter = GroqAdapter(
        Settings(groq_api_key="test"),
        client=ErrorGroqClient(TimeoutError("Request timed out")),
    )
    t_res = timeout_adapter.propose(user_prompt="test")
    assert t_res.recommendation is None
    assert t_res.timed_out is True

    rate_adapter = GroqAdapter(
        Settings(groq_api_key="test"),
        client=ErrorGroqClient(RuntimeError("HTTP 429 rate limit exceeded Bearer secret-xyz")),
    )
    r_res = rate_adapter.propose(user_prompt="test")
    assert r_res.recommendation is None
    assert r_res.rate_limited is True
    assert "secret-xyz" not in (r_res.error or "")


def test_superseded_policy_excluded_and_blocks_repeat_pattern():
    now = datetime(2026, 12, 15, tzinfo=UTC)
    policy = Policy(
        id="pol-cur",
        version="POL-2026-Q4",
        effective_from=now,
        is_current=True,
        require_grn=False,
    )
    vendor = Vendor(id="VND-001", name="Sri Sai Traders", registration_status="registered")
    inv = Invoice(
        id="INV-1",
        vendor_id="VND-001",
        invoice_number="SST-1",
        normalized_invoice_number="SST1",
        invoice_date=now,
        due_date=now,
        subtotal_paise=100000,
        tax_paise=18000,
        total_paise=118000,
    )
    match_res = match_invoice_three_way(
        invoice=inv,
        invoice_items=[],
        po=None,
        po_items=[],
        grns=[],
        grn_items=[],
        sibling_invoices=[],
        policy=policy,
        now=now,
    )
    old_evidence = [
        RetrievedEvidenceItem(
            memory_id="m1",
            source_case_id="EXC-001",
            vendor_id="VND-001",
            exception_type="rate_variance",
            decision_action="recommend_approve",
            reason="Old policy",
            date="2026-02-01",
            policy_version="POL-2026-Q1",
            verified_outcome="confirmed_valid",
            applicable=False,
            superseded=True,
        )
    ]
    gate = apply_policy_gate(
        raw_action="recommend_approve",
        vendor=vendor,
        invoice=inv,
        policy=policy,
        reviewer=Reviewer(id="R1", name="Lead", role="Lead", approval_limit_paise=10000000),
        match_result=match_res,
        evidence=old_evidence,
    )
    assert "superseded_precedent_excluded" in gate.safety_flags
    assert gate.evidence_status == "limited_evidence"


def test_restart_recovery_resumes_pending_outbox_with_stable_document_id():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        now = datetime(2026, 12, 15, tzinfo=UTC)
        session.add(Vendor(id="VND-001", name="Sri Sai Traders"))
        session.add(
            Reviewer(id="REV-PN", name="Priya", role="Lead", approval_limit_paise=10000000)
        )
        session.add(
            Invoice(
                id="INV-1",
                vendor_id="VND-001",
                invoice_number="SST-1",
                normalized_invoice_number="SST1",
                invoice_date=now,
                due_date=now,
                subtotal_paise=10000,
                tax_paise=1800,
                total_paise=11800,
            )
        )
        session.add(
            ExceptionCase(
                id="EXC-201",
                invoice_id="INV-1",
                vendor_id="VND-001",
                primary_type="rate_variance",
                status="resolved",
            )
        )
        session.add(
            Decision(
                id="DEC-1",
                case_id="EXC-201",
                reviewer_id="REV-PN",
                policy_version="POL-2026-Q4",
                action="recommend_approve",
                reason="Verified rounding.",
                idempotency_key="idem-restart-1",
            )
        )
        session.add(
            MemoryOperation(
                id="MOP-RESTART",
                decision_id="DEC-1",
                case_id="EXC-201",
                bank_id="ledgerloop-demo",
                document_id="EXC-201",
                status="pending",
            )
        )
        session.commit()

        fake_client = FakeHindsightClient()
        adapter = HindsightAdapter(Settings(), client=fake_client)
        ops = process_pending_memory_operations(session, adapter)
        assert len(ops) == 1
        assert ops[0].status == "processing"
        assert fake_client.retained[0]["document_id"] == "EXC-201"


def test_eval_parity_held_out_not_retained_and_exceptions_sorting():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        seed_demo_data(session, seed=42)

    app = create_app()
    fake_client = FakeHindsightClient()
    fake_hindsight = HindsightAdapter(
        Settings(hindsight_base_url="https://api.example", hindsight_api_key="k"),
        client=fake_client,
    )
    payload = json.dumps(
        {
            "action": "hold",
            "rationale": "Parity test.",
            "cited_memory_ids": [],
            "evidence_status": "no_precedent",
            "compliance_flags": [],
            "requires_human_review": True,
        }
    )
    fake_groq_client = FakeGroqClient([payload] * 12)
    fake_groq = GroqAdapter(Settings(groq_api_key="test"), client=fake_groq_client)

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

    # Check sorting by total_paise desc
    sorted_res = client.get("/api/v1/exceptions?sort_by=total_paise&sort_dir=desc")
    assert sorted_res.status_code == 200
    amounts = [r["total_paise"] for r in sorted_res.json()["items"]]
    assert amounts == sorted(amounts, reverse=True)
    assert "variance_display" in sorted_res.json()["items"][0]

    # Run 6-case evaluation (rounds 1-2 = 4 retained; round 3 held-out = 2 NOT retained)
    eval_res = client.post("/api/v1/evaluation/runs", json={"seed": 42, "max_cases": 6})
    assert eval_res.status_code == 200
    assert len(fake_client.retained) == 4  # held-out cases excluded from retention!
    assert len(fake_groq_client.calls) == 12  # 6 OFF + 6 ON
