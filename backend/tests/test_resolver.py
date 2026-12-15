import json
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from sqlmodel import Session, SQLModel, create_engine

from app.core.config import Settings
from app.integrations.groq_client import GroqAdapter
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import (
    ExceptionCase,
    GoodsReceiptNote,
    GRNItem,
    Invoice,
    InvoiceItem,
    POItem,
    Policy,
    PurchaseOrder,
    Reviewer,
    Vendor,
)
from app.services.resolver import generate_case_proposal
from tests.test_memory import FakeHindsightClient


class FakeGroqClient:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(
            completions=SimpleNamespace(create=self._create)
        )

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        content = self._responses.pop(0)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )


def _seed_single_case(reg: str = "registered") -> Session:
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    now = datetime(2026, 12, 15, tzinfo=UTC)
    session.add(Vendor(id="VND-001", name="Sri Sai Traders", registration_status=reg))
    session.add(Policy(id="pol-1", version="POL-2026-Q4", effective_from=now, is_current=True))
    session.add(
        Reviewer(id="REV-PN", name="Priya Nair", role="Lead", approval_limit_paise=50000000)
    )
    session.add(PurchaseOrder(id="PO-1", vendor_id="VND-001", total_paise=18100000))
    session.add(
        POItem(
            id="POI-1",
            po_id="PO-1",
            line_ref="10",
            description="Steel",
            ordered_qty=100,
            unit_price_paise=181000,
        )
    )
    session.add(GoodsReceiptNote(id="GRN-1", po_id="PO-1", accepted_date=now - timedelta(days=1)))
    session.add(GRNItem(id="GRNI-1", grn_id="GRN-1", line_ref="10", received_qty=100))
    session.add(
        Invoice(
            id="INV-1",
            vendor_id="VND-001",
            po_id="PO-1",
            invoice_number="SST-2287",
            normalized_invoice_number="SST2287",
            invoice_date=now,
            due_date=now + timedelta(days=15),
            subtotal_paise=18420000,
            tax_paise=3315600,
            total_paise=21735600,
        )
    )
    session.add(
        InvoiceItem(
            id="INVI-1",
            invoice_id="INV-1",
            line_ref="10",
            description="Steel",
            qty=100,
            unit_price_paise=184200,
            tax_paise=3315600,
        )
    )
    session.add(
        ExceptionCase(
            id="EXC-201",
            invoice_id="INV-1",
            vendor_id="VND-001",
            primary_type="rate_variance",
            status="open",
            version=1,
        )
    )
    session.commit()
    return session


def test_unknown_citation_is_stripped_and_flagged():
    session = _seed_single_case()
    payload = json.dumps(
        {
            "action": "recommend_approve",
            "rationale": "Consistent with precedent.",
            "cited_memory_ids": ["mem-real-001", "mem-hallucinated-999"],
            "evidence_status": "limited_evidence",
            "compliance_flags": [],
            "requires_human_review": True,
        }
    )
    groq = GroqAdapter(Settings(groq_api_key="test"), client=FakeGroqClient([payload]))
    hindsight = HindsightAdapter(Settings(), client=FakeHindsightClient())

    prop = generate_case_proposal(
        session=session,
        case_id="EXC-201",
        memory_mode="on",
        expected_version=1,
        bank_id="ledgerloop-demo",
        hindsight=hindsight,
        groq=groq,
    )
    assert prop.cited_memory_ids_json == ["mem-real-001"]
    assert "unknown_citation_stripped" in prop.safety_flags_json
    assert prop.final_action == "recommend_approve"


def test_malformed_json_retries_once_then_safe_escalates():
    session = _seed_single_case()
    groq = GroqAdapter(
        Settings(groq_api_key="test"),
        client=FakeGroqClient(["{bad json", "{still bad"]),
    )
    hindsight = HindsightAdapter(Settings(), client=FakeHindsightClient())

    prop = generate_case_proposal(
        session=session,
        case_id="EXC-201",
        memory_mode="off",
        expected_version=1,
        bank_id="ledgerloop-demo",
        hindsight=hindsight,
        groq=groq,
    )
    assert len(groq._client.calls) == 2  # retried once
    assert prop.final_action == "escalate"
    assert "model_fallback_escalation" in prop.safety_flags_json


def test_policy_gate_overrides_llm_for_unregistered_vendor():
    session = _seed_single_case(reg="unregistered")
    payload = json.dumps(
        {
            "action": "recommend_approve",
            "rationale": "Looks fine.",
            "cited_memory_ids": [],
            "evidence_status": "no_precedent",
            "compliance_flags": [],
            "requires_human_review": True,
        }
    )
    groq = GroqAdapter(Settings(groq_api_key="test"), client=FakeGroqClient([payload]))
    hindsight = HindsightAdapter(Settings(), client=FakeHindsightClient())

    prop = generate_case_proposal(
        session=session,
        case_id="EXC-201",
        memory_mode="on",
        expected_version=1,
        bank_id="ledgerloop-demo",
        hindsight=hindsight,
        groq=groq,
    )
    assert prop.raw_action == "recommend_approve"
    assert prop.final_action == "escalate"
    assert prop.gate_overridden is True
