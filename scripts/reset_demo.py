"""Reset synthetic SQLite demo database when DEMO_RESET_ENABLED=true."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from sqlmodel import Session, select

from app.core.config import get_settings
from app.core.database import engine, init_db
from app.models.entities import (
    AuditEvent,
    Decision,
    ExceptionCase,
    GRNItem,
    GoodsReceiptNote,
    Invoice,
    InvoiceItem,
    MemoryOperation,
    POItem,
    Proposal,
    PurchaseOrder,
    Vendor,
)
from app.services.seed import seed_demo_data


def main() -> int:
    settings = get_settings()
    if not settings.demo_reset_enabled:
        print("REFUSED: Set DEMO_RESET_ENABLED=true to reset synthetic demo data.")
        return 1

    init_db()
    with Session(engine) as session:
        for model in (
            MemoryOperation,
            AuditEvent,
            Decision,
            Proposal,
            ExceptionCase,
            InvoiceItem,
            Invoice,
            GRNItem,
            GoodsReceiptNote,
            POItem,
            PurchaseOrder,
            Vendor,
        ):
            for row in session.exec(select(model)).all():
                session.delete(row)
        session.commit()
        summary = seed_demo_data(session, seed=42)
        print(f"Demo reset complete: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
