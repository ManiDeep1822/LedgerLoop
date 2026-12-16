from __future__ import annotations

import random
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.core.tenant import set_tenant_context
from app.models.entities import Customer
from app.services.tax import compute_gstin_check_digit

CUST_PREFIXES = [
    "Bharat",
    "Indus",
    "Navaratna",
    "Surya",
    "Pragati",
    "Shakti",
    "Kiran",
    "Delta",
    "Omega",
    "Prime",
    "Atlas",
    "Metro",
    "Global",
    "National",
    "United",
    "Reliant",
    "Precision",
    "Dynamic",
    "Sterling",
    "Continental",
]
CUST_TYPES = [
    "Manufacturing Ltd.",
    "Engineering Works",
    "Tech Parks Pvt. Ltd.",
    "Retail Chains LLP",
    "Logistics Hub",
    "Pharma Labs Pvt. Ltd.",
    "Auto Components Ltd.",
    "Textiles & Apparel",
    "Food Processing Co.",
    "Infrastructure Pvt. Ltd.",
]
STATES = [
    ("36", "Hyderabad, Telangana"),
    ("29", "Bengaluru, Karnataka"),
    ("37", "Vijayawada, Andhra Pradesh"),
    ("27", "Pune, Maharashtra"),
    ("33", "Chennai, Tamil Nadu"),
    ("24", "Ahmedabad, Gujarat"),
]


def _make_cust_gstin(state_code: str, idx: int) -> str:
    pan = f"AABCC{2000 + idx:04d}M"
    base14 = f"{state_code}{pan}1Z"
    return base14 + compute_gstin_check_digit(base14)


def ensure_customers(
    session: Session,
    *,
    org_id: str,
    count: int,
    rng: random.Random,
) -> list[Customer]:
    set_tenant_context(session, org_id)
    existing = {
        c.id: c for c in session.exec(select(Customer).where(Customer.org_id == org_id)).all()
    }
    now = datetime.now(UTC)
    tag = org_id[-4:].upper()
    customers: list[Customer] = []
    for idx in range(1, count + 1):
        cid = f"CUST-{tag}-{idx:04d}"
        if cid in existing:
            customers.append(existing[cid])
            continue
        st_code, city_state = STATES[(idx - 1) % len(STATES)]
        name = (
            f"{CUST_PREFIXES[(idx - 1) % len(CUST_PREFIXES)]} "
            f"{CUST_TYPES[((idx - 1) // len(CUST_PREFIXES)) % len(CUST_TYPES)]}"
        )
        if idx > len(CUST_PREFIXES):
            name = f"{name} #{idx}"
        cust = Customer(
            id=cid,
            org_id=org_id,
            customer_code=f"C{tag}{idx:04d}",
            legal_name=f"{name} [DEMO]",
            trading_name=name,
            gstin=_make_cust_gstin(st_code, idx),
            pan_masked="AABCC****M",
            contact_name=f"Accounts Payable {idx}",
            contact_email=f"ap.c{idx:04d}@customer-demo.example.com",
            contact_phone=f"+91-00000-{20000 + idx:05d}",
            billing_address=f"Suite {100 + idx}, Commercial Park, {city_state}",
            shipping_address=f"Warehouse Gate {1 + (idx % 8)}, {city_state}",
            payment_terms_days=rng.choice([15, 30, 30, 45, 60]),
            credit_limit_paise=rng.choice([500_000_00, 1_000_000_00, 2_500_000_00, 5_000_000_00]),
            currency="INR",
            status="active",
            created_at=now,
            updated_at=now,
        )
        session.add(cust)
        customers.append(cust)
    session.commit()
    set_tenant_context(session, org_id)
    return customers
