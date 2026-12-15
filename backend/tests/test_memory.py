from datetime import UTC, datetime
from types import SimpleNamespace

from sqlmodel import Session, SQLModel, create_engine

from app.core.config import Settings
from app.integrations.hindsight import HindsightAdapter
from app.models.entities import (
    Decision,
    ExceptionCase,
    Invoice,
    MemoryOperation,
    Policy,
    Reviewer,
    Vendor,
)
from app.services.memory import process_pending_memory_operations, retry_memory_operation


class FakeHindsightClient:
    def __init__(self, fail_retain: bool = False) -> None:
        self.fail_retain = fail_retain
        self.retained: list[dict] = []
        self.operations = SimpleNamespace(
            get_operation_status=lambda bank_id, operation_id: SimpleNamespace(status="completed")
        )

    def create_bank(self, **kwargs):
        return SimpleNamespace(**kwargs)

    def retain(self, **kwargs):
        if self.fail_retain:
            raise RuntimeError("Hindsight timeout Bearer secret-token-123")
        self.retained.append(kwargs)
        return SimpleNamespace(operation_id="op-hindsight-001")

    def recall(self, **kwargs):
        return SimpleNamespace(
            results=[
                SimpleNamespace(
                    id="mem-real-001",
                    text="Approved 1.8% rounding tolerance for Sri Sai Traders.",
                    document_id="EXC-001",
                    metadata={
                        "case_id": "EXC-001",
                        "vendor_id": "VND-001",
                        "exception_type": "rate_variance",
                        "decision_action": "recommend_approve",
                        "policy_version": "POL-2026-Q4",
                        "date": "2026-12-01",
                        "verified_outcome": "confirmed_valid",
                    },
                )
            ]
        )


def _setup_session_with_op() -> tuple[Session, MemoryOperation]:
    engine = create_engine("sqlite:///:memory:")
    SQLModel.metadata.create_all(engine)
    session = Session(engine)
    now = datetime(2026, 12, 15, tzinfo=UTC)
    session.add(Vendor(id="VND-001", name="Sri Sai Traders"))
    session.add(Policy(id="pol-1", version="POL-2026-Q4", effective_from=now, is_current=True))
    session.add(
        Reviewer(id="REV-PN", name="Priya Nair", role="Lead", approval_limit_paise=10000000)
    )
    session.add(
        Invoice(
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
            reason="Approved vendor rounding.",
            idempotency_key="idem-1",
        )
    )
    op = MemoryOperation(
        id="MOP-1",
        decision_id="DEC-1",
        case_id="EXC-201",
        bank_id="ledgerloop-demo",
        document_id="EXC-201",
        status="pending",
    )
    session.add(op)
    session.commit()
    return session, op


def test_outbox_retain_and_poll_sync():
    session, op = _setup_session_with_op()
    adapter = HindsightAdapter(Settings(), client=FakeHindsightClient())

    # Step 1: pending -> processing (with provider_operation_id)
    processed = process_pending_memory_operations(session, adapter)
    assert len(processed) == 1
    assert processed[0].status == "processing"
    assert processed[0].provider_operation_id == "op-hindsight-001"

    # Step 2: processing -> synchronized via operation_status poll
    polled = process_pending_memory_operations(session, adapter)
    assert polled[0].status == "synchronized"


def test_outbox_failure_redacts_secrets_and_allows_retry():
    session, op = _setup_session_with_op()
    failing_adapter = HindsightAdapter(Settings(), client=FakeHindsightClient(fail_retain=True))

    failed = process_pending_memory_operations(session, failing_adapter)
    assert failed[0].status == "failed"
    assert failed[0].retry_count == 1
    assert "secret-token-123" not in (failed[0].last_error or "")

    working_adapter = HindsightAdapter(Settings(), client=FakeHindsightClient(fail_retain=False))
    retried = retry_memory_operation(session, working_adapter, failed[0])
    assert retried.status == "processing"


def test_recall_returns_real_ids_and_degrades_honestly_when_unconfigured():
    unconfigured = HindsightAdapter(Settings(hindsight_base_url="", hindsight_api_key=""))
    degraded = unconfigured.recall_for_exception(
        bank_id="ledgerloop-demo",
        query="rate variance",
        vendor_id="VND-001",
        exception_type="rate_variance",
        current_policy_version="POL-2026-Q4",
    )
    assert degraded.degraded is True
    assert degraded.items == []

    configured = HindsightAdapter(Settings(), client=FakeHindsightClient())
    ok = configured.recall_for_exception(
        bank_id="ledgerloop-demo",
        query="rate variance",
        vendor_id="VND-001",
        exception_type="rate_variance",
        current_policy_version="POL-2026-Q4",
    )
    assert ok.degraded is False
    assert len(ok.items) == 1
    assert ok.items[0].memory_id == "mem-real-001"
