from __future__ import annotations

import random
from datetime import UTC, datetime

from sqlmodel import Session, select

from app.core.tenant import set_tenant_context
from app.models.entities import Vendor
from app.services.tax import compute_gstin_check_digit

VENDOR_PREFIXES = [
    "Deccan",
    "Vindhya",
    "Sahyadri",
    "Godavari",
    "Narmada",
    "Cauvery",
    "Kaveri",
    "Coromandel",
    "Malabar",
    "Konkan",
    "Nilgiri",
    "Satpura",
    "Aravalli",
    "Chola",
    "Kakatiya",
    "Hoysala",
    "Maratha",
    "Nizam",
    "Southern",
    "Peninsular",
    "Apex",
    "Zenith",
    "Meridian",
    "Vertex",
    "Pioneer",
    "Summit",
    "Crest",
    "Beacon",
    "Trident",
    "Vanguard",
]
VENDOR_SUFFIXES = [
    "Industrial Supplies Pvt. Ltd.",
    "Safety Gear Co.",
    "Electricals & Switchgear LLP",
    "Packaging Solutions Pvt. Ltd.",
    "Office & IT Systems",
    "Logistics & Freight Carriers",
    "Facility Services Pvt. Ltd.",
    "Warehousing Equipments LLP",
]
STATES = [
    ("36", "Hyderabad, Telangana", "HYD"),
    ("29", "Bengaluru, Karnataka", "BLR"),
    ("37", "Vijayawada, Andhra Pradesh", "VJA"),
    ("27", "Pune, Maharashtra", "PNQ"),
    ("33", "Chennai, Tamil Nadu", "MAA"),
    ("07", "New Delhi, Delhi", "DEL"),
]
TERMS = ["Net 15", "Net 30", "Net 30", "Net 45", "Net 60"]


def _make_gstin(state_code: str, idx: int) -> str:
    pan = f"AABCV{1000 + idx:04d}K"
    base14 = f"{state_code}{pan}1Z"
    return base14 + compute_gstin_check_digit(base14)


def ensure_vendors(
    session: Session,
    *,
    org_id: str,
    count: int,
    rng: random.Random,
) -> list[Vendor]:
    set_tenant_context(session, org_id)
    existing = {v.id: v for v in session.exec(select(Vendor).where(Vendor.org_id == org_id)).all()}
    now = datetime.now(UTC)
    tag = org_id[-4:].upper()
    vendors: list[Vendor] = []
    for idx in range(1, count + 1):
        vid = f"VND-{tag}-{idx:04d}"
        if vid in existing:
            vendors.append(existing[vid])
            continue
        st_code, city_state, hub = STATES[(idx - 1) % len(STATES)]
        name = (
            f"{VENDOR_PREFIXES[(idx - 1) % len(VENDOR_PREFIXES)]} "
            f"{VENDOR_SUFFIXES[((idx - 1) // len(VENDOR_PREFIXES)) % len(VENDOR_SUFFIXES)]}"
        )
        if idx > len(VENDOR_PREFIXES):
            name = f"{name} ({hub}-{idx})"
        msme = "micro" if idx % 5 == 0 else ("small" if idx % 3 == 0 else "none")
        v = Vendor(
            id=vid,
            org_id=org_id,
            name=name,
            vendor_code=f"V{tag}{idx:04d}",
            legal_name=f"{name} [DEMO]",
            trading_name=name,
            gstin=_make_gstin(st_code, idx),
            pan_masked="AABCV****K",
            registered_address=f"Plot {10 + idx}, Industrial Estate, {city_state}",
            billing_address=f"Plot {10 + idx}, Industrial Estate, {city_state}",
            contact_name=f"Vendor Desk {idx}",
            contact_email=f"billing.v{idx:04d}@vendor-demo.example.com",
            contact_phone=f"+91-00000-{10000 + idx:05d}",
            currency="INR",
            msme_category=msme,
            msme_verified=(msme != "none"),
            bank_account_masked=f"XXXXXX{4000 + idx:04d}",
            bank_ifsc=f"DEMO000{100 + (idx % 50):04d}",
            bank_beneficiary_name=name,
            registration_status="unregistered" if idx % 25 == 0 else "registered",
            written_terms=rng.choice(TERMS),
            active=(idx % 40 != 0),
            created_at=now,
            updated_at=now,
        )
        session.add(v)
        vendors.append(v)
    session.commit()
    set_tenant_context(session, org_id)
    return vendors
