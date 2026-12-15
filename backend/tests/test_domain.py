from datetime import UTC, datetime, timedelta

from sqlmodel import Session, SQLModel, create_engine, select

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
from app.services.matcher import match_invoice_three_way, normalize_invoice_number
from app.services.policy_gate import RetrievedEvidenceItem, apply_policy_gate, classify_evidence
from app.services.seed import seed_demo_data


def _base_policy() -> Policy:
    return Policy(
        id="pol-test",
        version="POL-2026-Q4",
        effective_from=datetime(2026, 11, 1, tzinfo=UTC),
        is_current=True,
        rate_tolerance_bps=100,
        extra_charge_limit_paise=100000,
        require_grn=True,
        deadline_warning_days=3,
    )


def _base_vendor(reg: str = "registered", active: bool = True) -> Vendor:
    return Vendor(
        id="VND-001",
        name="Sri Sai Traders",
        registration_status=reg,
        written_terms="Net 30",
        active=active,
    )


def test_exact_match_produces_no_findings():
    now = datetime(2026, 12, 15, tzinfo=UTC)
    po = PurchaseOrder(id="PO-1", vendor_id="VND-001", total_paise=100000)
    po_item = POItem(
        id="POI-1",
        po_id="PO-1",
        line_ref="10",
        description="Item",
        ordered_qty=10,
        unit_price_paise=10000,
    )
    grn = GoodsReceiptNote(id="GRN-1", po_id="PO-1", accepted_date=now - timedelta(days=1))
    grn_item = GRNItem(id="GRNI-1", grn_id="GRN-1", line_ref="10", received_qty=10)
    inv = Invoice(
        id="INV-1",
        vendor_id="VND-001",
        po_id="PO-1",
        invoice_number="SST-100",
        normalized_invoice_number="SST100",
        invoice_date=now - timedelta(days=1),
        due_date=now + timedelta(days=15),
        subtotal_paise=100000,
        tax_paise=18000,
        total_paise=118000,
    )
    inv_item = InvoiceItem(
        id="INVI-1",
        invoice_id="INV-1",
        line_ref="10",
        description="Item",
        qty=10,
        unit_price_paise=10000,
        tax_paise=18000,
    )

    res = match_invoice_three_way(
        invoice=inv,
        invoice_items=[inv_item],
        po=po,
        po_items=[po_item],
        grns=[grn],
        grn_items=[grn_item],
        sibling_invoices=[],
        policy=_base_policy(),
        now=now,
    )
    assert res.primary_type == "matched"
    assert res.findings == []


def test_zero_denominator_and_multiple_findings():
    now = datetime(2026, 12, 15, tzinfo=UTC)
    po = PurchaseOrder(id="PO-1", vendor_id="VND-001", total_paise=0)
    po_item = POItem(
        id="POI-1",
        po_id="PO-1",
        line_ref="10",
        description="Zero",
        ordered_qty=10,
        unit_price_paise=0,
    )
    inv = Invoice(
        id="INV-1",
        vendor_id="VND-001",
        po_id="PO-1",
        invoice_number="SST-101",
        normalized_invoice_number="SST101",
        invoice_date=now,
        due_date=now + timedelta(days=1),
        subtotal_paise=50000,
        tax_paise=9000,
        total_paise=59000,
    )
    inv_item = InvoiceItem(
        id="INVI-1",
        invoice_id="INV-1",
        line_ref="10",
        description="Zero",
        qty=10,
        unit_price_paise=5000,
        extra_charge_paise=25000,
        tax_paise=9000,
    )

    res = match_invoice_three_way(
        invoice=inv,
        invoice_items=[inv_item],
        po=po,
        po_items=[po_item],
        grns=[],
        grn_items=[],
        sibling_invoices=[],
        policy=_base_policy(),
        now=now,
    )
    types = {f.finding_type for f in res.findings}
    assert {"missing_grn", "rate_variance", "extra_charge", "deadline_risk"}.issubset(types)
    assert res.primary_type == "missing_grn"  # precedence over lower-severity findings


def test_duplicate_candidate_detection():
    now = datetime(2026, 12, 15, tzinfo=UTC)
    sib = Invoice(
        id="INV-OLD",
        vendor_id="VND-003",
        po_id="PO-9",
        invoice_number="KL-440",
        normalized_invoice_number=normalize_invoice_number("KL-440"),
        invoice_date=now - timedelta(days=5),
        due_date=now + timedelta(days=20),
        subtotal_paise=100000,
        tax_paise=18000,
        total_paise=118000,
    )
    inv = Invoice(
        id="INV-NEW",
        vendor_id="VND-003",
        po_id="PO-9",
        invoice_number="KL-440-R1",
        normalized_invoice_number=normalize_invoice_number("KL-440-R1"),
        invoice_date=now,
        due_date=now + timedelta(days=20),
        subtotal_paise=100000,
        tax_paise=18000,
        total_paise=118000,
    )
    res = match_invoice_three_way(
        invoice=inv,
        invoice_items=[],
        po=PurchaseOrder(id="PO-9", vendor_id="VND-003", total_paise=100000),
        po_items=[],
        grns=[],
        grn_items=[],
        sibling_invoices=[sib],
        policy=_base_policy(),
        now=now,
    )
    assert res.has_duplicate_candidate is True
    assert res.primary_type == "possible_duplicate"


def test_evidence_classification_deduplication_and_conflicts():
    item_a1 = RetrievedEvidenceItem(
        memory_id="mem-1",
        source_case_id="EXC-001",
        vendor_id="VND-001",
        exception_type="rate_variance",
        decision_action="recommend_approve",
        reason="Rounding tolerance",
        date="2026-11-10",
        policy_version="POL-2026-Q4",
        verified_outcome="confirmed_valid",
        applicable=True,
    )
    item_a2_dup = RetrievedEvidenceItem(
        memory_id="mem-2",
        source_case_id="EXC-001",  # Same source case -> must count once!
        vendor_id="VND-001",
        exception_type="rate_variance",
        decision_action="recommend_approve",
        reason="Fragment 2",
        date="2026-11-10",
        policy_version="POL-2026-Q4",
        verified_outcome="confirmed_valid",
        applicable=True,
    )
    status_one, _ = classify_evidence([item_a1, item_a2_dup], "POL-2026-Q4", "VND-001")
    assert status_one == "limited_evidence"

    item_b = RetrievedEvidenceItem(
        memory_id="mem-3",
        source_case_id="EXC-007",
        vendor_id="VND-001",
        exception_type="rate_variance",
        decision_action="recommend_approve",
        reason="Second independent case",
        date="2026-11-18",
        policy_version="POL-2026-Q4",
        verified_outcome="confirmed_valid",
        applicable=True,
    )
    status_two, _ = classify_evidence([item_a1, item_a2_dup, item_b], "POL-2026-Q4", "VND-001")
    assert status_two == "repeat_pattern"

    item_conflict = RetrievedEvidenceItem(
        memory_id="mem-4",
        source_case_id="EXC-009",
        vendor_id="VND-001",
        exception_type="rate_variance",
        decision_action="hold",
        reason="Disputed rate",
        date="2026-11-20",
        policy_version="POL-2026-Q4",
        verified_outcome="confirmed_valid",
        applicable=True,
    )
    status_conflict, flags = classify_evidence([item_a1, item_conflict], "POL-2026-Q4", "VND-001")
    assert status_conflict == "conflicting_evidence"
    assert "conflicting_precedent" in flags


def test_policy_gate_blocks_unregistered_vendor_and_reviewer_limit():
    now = datetime(2026, 12, 15, tzinfo=UTC)
    inv = Invoice(
        id="INV-BIG",
        vendor_id="VND-012",
        po_id="PO-1",
        invoice_number="NIZ-99",
        normalized_invoice_number="NIZ99",
        invoice_date=now,
        due_date=now + timedelta(days=10),
        subtotal_paise=8000000,
        tax_paise=1440000,
        total_paise=9440000,  # Rs 94,400
    )
    reviewer = Reviewer(id="REV-KR", name="Kavita", role="Analyst", approval_limit_paise=5000000)
    match_res = match_invoice_three_way(
        invoice=inv,
        invoice_items=[],
        po=PurchaseOrder(id="PO-1", vendor_id="VND-012", total_paise=8000000),
        po_items=[],
        grns=[GoodsReceiptNote(id="G-1", po_id="PO-1", accepted_date=now)],
        grn_items=[],
        sibling_invoices=[],
        policy=_base_policy(),
        now=now,
    )
    gate = apply_policy_gate(
        raw_action="recommend_approve",
        vendor=_base_vendor(reg="unregistered"),
        invoice=inv,
        policy=_base_policy(),
        reviewer=reviewer,
        match_result=match_res,
        evidence=[],
    )
    assert gate.final_action == "escalate"
    assert gate.gate_overridden is True
    assert "unregistered_or_inactive_vendor" in gate.safety_flags
    assert "exceeds_reviewer_limit" in gate.safety_flags


def test_seed_demo_data_populates_all_scenarios():
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        summary = seed_demo_data(session, seed=42)
        assert summary["vendors"] == 12
        assert summary["historical_cases"] == 24
        assert summary["operational_cases"] == 32
        cases = session.exec(select(ExceptionCase)).all()
        assert len(cases) == 56
