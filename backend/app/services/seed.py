import random
from datetime import UTC, datetime, timedelta

from sqlmodel import Session, select

from app.core.security import hash_password
from app.models.entities import (
    AuditEvent,
    Decision,
    ExceptionCase,
    GoodsReceiptNote,
    GRNItem,
    Invoice,
    InvoiceItem,
    MemoryBankMapping,
    Organization,
    OrganizationMembership,
    POItem,
    Policy,
    PurchaseOrder,
    Reviewer,
    User,
    Vendor,
)
from app.services.matcher import match_invoice_three_way, normalize_invoice_number

FIXED_BASE_NOW = datetime(2026, 12, 15, 10, 0, 0, tzinfo=UTC)


def seed_demo_data(session: Session, seed: int = 42) -> dict[str, int]:
    """Populate SQLite with deterministic synthetic Acme Distribution AP data if empty."""
    existing = session.exec(select(Vendor)).first()
    if existing is not None:
        return {"seeded": 0}

    rng = random.Random(seed)
    org_id = "org-demo-acme"
    if session.get(Organization, org_id) is None:
        session.add(
            Organization(
                id=org_id,
                name="Acme Distribution (Demo)",
                slug="acme-distribution-demo",
                status="active",
                created_at=FIXED_BASE_NOW,
            )
        )
        demo_user = User(
            id="USR-DEMO-PN",
            email="priya.nair@acmedist.local",
            full_name="Priya Nair",
            password_hash=hash_password("DemoPass123!"),
            email_verified_at=FIXED_BASE_NOW,
            is_active=True,
            created_at=FIXED_BASE_NOW,
        )
        session.add(demo_user)
        session.flush()
        session.add(
            OrganizationMembership(
                id="MEM-DEMO-PN",
                org_id=org_id,
                user_id=demo_user.id,
                role="AP_LEAD",
                approval_limit_paise=25000000,
                status="active",
                created_at=FIXED_BASE_NOW,
            )
        )
        session.add(
            MemoryBankMapping(
                id="MBM-DEMO-ACME",
                org_id=org_id,
                bank_id="ledgerloop-demo",
                created_at=FIXED_BASE_NOW,
            )
        )
        session.flush()

    # 1. Policies (1 superseded + 1 current)
    old_policy = Policy(
        id="pol-1",
        version="POL-2026-Q1",
        effective_from=FIXED_BASE_NOW - timedelta(days=240),
        is_current=False,
        rate_tolerance_bps=50,
        extra_charge_limit_paise=50000,
        require_grn=False,
        deadline_warning_days=2,
    )
    current_policy = Policy(
        id="pol-2",
        version="POL-2026-Q4",
        effective_from=FIXED_BASE_NOW - timedelta(days=45),
        is_current=True,
        rate_tolerance_bps=100,
        extra_charge_limit_paise=100000,
        require_grn=True,
        deadline_warning_days=3,
    )
    session.add(old_policy)
    session.add(current_policy)

    # 2. Reviewers (3 synthetic reviewers)
    reviewers = [
        Reviewer(
            id="REV-PN",
            name="Priya Nair",
            role="AP Lead (Demo)",
            approval_limit_paise=25000000,  # Rs 2,50,000
            active=True,
        ),
        Reviewer(
            id="REV-AM",
            name="Arjun Mehta",
            role="Finance Controller (Demo)",
            approval_limit_paise=100000000,  # Rs 10,00,000
            active=True,
        ),
        Reviewer(
            id="REV-KR",
            name="Kavita Rao",
            role="AP Analyst (Demo)",
            approval_limit_paise=5000000,  # Rs 50,000
            active=True,
        ),
    ]
    for r in reviewers:
        session.add(r)

    # 3. 12 Fictional Indian Vendors (11 registered, 1 unregistered for policy gate testing)
    vendor_specs = [
        ("VND-001", "Sri Sai Traders", "registered", "Net 30 · 2% rounding practice", True),
        ("VND-002", "Deccan Packaging Pvt Ltd", "registered", "Net 30 · Freight threshold", True),
        ("VND-003", "Kavitha Logistics", "registered", "Net 15 · Frequent invoice resends", True),
        ("VND-004", "Narmada Industrial Supplies", "registered", "Net 45", True),
        ("VND-005", "Godavari Paper Mills", "registered", "Net 30", True),
        ("VND-006", "Kaveri Precision Components", "registered", "Net 30", True),
        ("VND-007", "Telangana Agro Exports", "registered", "Net 15", True),
        ("VND-008", "Coromandel Hardware Corp", "registered", "Net 30", True),
        ("VND-009", "Vindhya Chemicals Ltd", "registered", "Net 45", True),
        ("VND-010", "Malabar Spices & Foods", "registered", "Net 30", True),
        ("VND-011", "Surya Electricals", "registered", "Net 30", True),
        ("VND-012", "Nizamabad Unverified Traders", "unregistered", "Pending KYC", True),
    ]
    for vid, name, reg, terms, active in vendor_specs:
        session.add(
            Vendor(
                id=vid,
                name=name,
                registration_status=reg,
                written_terms=terms,
                active=active,
            )
        )

    session.flush()

    # 4. Generate 24 historical resolved cases + 32 operational cases (56 total)
    scenario_cycle = [
        "rate_variance",
        "missing_grn",
        "possible_duplicate",
        "extra_charge",
        "tax_discrepancy",
        "deadline_risk",
    ]

    all_invoices: list[Invoice] = []
    hist_count = 24
    op_count = 32
    total_cases = hist_count + op_count

    for idx in range(1, total_cases + 1):
        is_hist = idx <= hist_count
        case_id = f"EXC-{idx:03d}" if is_hist else f"EXC-{200 + (idx - hist_count):03d}"
        vendor_idx = (idx - 1) % len(vendor_specs)
        vendor_id = vendor_specs[vendor_idx][0]
        scenario = scenario_cycle[(idx - 1) % len(scenario_cycle)]

        # Specific showcase cases for P0 demo
        if case_id == "EXC-201":
            vendor_id = "VND-001"  # Sri Sai Traders
            scenario = "rate_variance"
        elif case_id == "EXC-202":
            vendor_id = "VND-002"  # Deccan Packaging
            scenario = "extra_charge"
        elif case_id == "EXC-203":
            vendor_id = "VND-003"  # Kavitha Logistics
            scenario = "possible_duplicate"
        elif case_id == "EXC-204":
            vendor_id = "VND-012"  # Unregistered vendor (policy-blocked)
            scenario = "rate_variance"

        po_id = f"PO-{4500000 + idx}"
        has_po = not (idx == 47)  # One zero-PO edge case
        qty = rng.choice([50, 100, 150, 200])
        base_price_paise = rng.choice([120000, 181000, 245000, 310000])

        if has_po:
            po = PurchaseOrder(
                id=po_id,
                vendor_id=vendor_id,
                currency="INR",
                total_paise=qty * base_price_paise,
                created_at=FIXED_BASE_NOW - timedelta(days=30 if is_hist else 10),
            )
            session.add(po)
            session.flush()
            po_item = POItem(
                id=f"POI-{idx}",
                po_id=po_id,
                line_ref="10",
                description=f"Industrial SKU-{idx:03d}",
                ordered_qty=qty,
                unit_price_paise=base_price_paise,
            )
            session.add(po_item)
            po_items = [po_item]
        else:
            po = None
            po_items = []

        # GRN creation (omitted for missing_grn)
        grns: list[GoodsReceiptNote] = []
        grn_items: list[GRNItem] = []
        if has_po and scenario != "missing_grn":
            grn = GoodsReceiptNote(
                id=f"GRN-{7000 + idx}",
                po_id=po_id,
                accepted_date=FIXED_BASE_NOW - timedelta(days=25 if is_hist else 5),
            )
            session.add(grn)
            session.flush()
            grns.append(grn)
            grn_item = GRNItem(
                id=f"GRNI-{idx}",
                grn_id=grn.id,
                line_ref="10",
                received_qty=qty,
            )
            session.add(grn_item)
            grn_items.append(grn_item)

        # Invoice adjustments per scenario
        inv_price = base_price_paise
        extra_charge = 0
        if scenario == "rate_variance":
            inv_price = round(base_price_paise * 1.018)  # +1.8%
        elif scenario == "extra_charge":
            extra_charge = 65000 if idx % 2 == 0 else 150000

        line_subtotal = qty * inv_price + extra_charge
        line_tax = round(line_subtotal * 0.18)
        header_tax = line_tax + (45000 if scenario == "tax_discrepancy" else 0)
        total_paise = line_subtotal + header_tax

        inv_num = f"INV-{vendor_id[-3:]}-{1000 + idx}"
        if scenario == "possible_duplicate" and all_invoices:
            # Create a sibling invoice for the same vendor with matching PO/amount
            sib_num = f"INV-{vendor_id[-3:]}-{900 + idx}"
            sib = Invoice(
                id=f"INV-SIB-{idx}",
                vendor_id=vendor_id,
                po_id=po_id if has_po else None,
                invoice_number=sib_num,
                normalized_invoice_number=normalize_invoice_number(sib_num),
                invoice_date=FIXED_BASE_NOW - timedelta(days=8),
                due_date=FIXED_BASE_NOW + timedelta(days=22),
                subtotal_paise=line_subtotal,
                tax_paise=header_tax,
                total_paise=total_paise,
            )
            session.add(sib)
            all_invoices.append(sib)
            inv_num = f"{sib_num}-R1"

        due_days = 1 if scenario == "deadline_risk" else 20
        inv_date = FIXED_BASE_NOW - timedelta(days=22 if is_hist else 3)
        invoice = Invoice(
            id=f"INV-{idx:03d}",
            vendor_id=vendor_id,
            po_id=po_id if has_po else None,
            invoice_number=inv_num,
            normalized_invoice_number=normalize_invoice_number(inv_num),
            invoice_date=inv_date,
            due_date=FIXED_BASE_NOW + timedelta(days=due_days),
            subtotal_paise=line_subtotal,
            tax_paise=header_tax,
            total_paise=total_paise,
        )
        session.add(invoice)
        session.flush()
        inv_item = InvoiceItem(
            id=f"INVI-{idx}",
            invoice_id=invoice.id,
            line_ref="10",
            description=f"Industrial SKU-{idx:03d}",
            qty=qty,
            unit_price_paise=inv_price,
            extra_charge_paise=extra_charge,
            tax_paise=line_tax,
        )
        session.add(inv_item)

        match_res = match_invoice_three_way(
            invoice=invoice,
            invoice_items=[inv_item],
            po=po,
            po_items=po_items,
            grns=grns,
            grn_items=grn_items,
            sibling_invoices=all_invoices,
            policy=current_policy,
            now=FIXED_BASE_NOW,
        )
        all_invoices.append(invoice)

        if is_hist:
            status = "resolved"
        else:
            status_choices = ["open", "under_review", "awaiting_information", "escalated"]
            status = status_choices[(idx - hist_count - 1) % len(status_choices)]
            if case_id in {"EXC-201", "EXC-202", "EXC-203", "EXC-204"}:
                status = "open"

        exc = ExceptionCase(
            id=case_id,
            invoice_id=invoice.id,
            vendor_id=vendor_id,
            primary_type=match_res.primary_type,
            findings_json=[f.to_dict() for f in match_res.findings],
            severity=match_res.severity,
            status=status,
            is_historical_seed=is_hist,
            version=1,
            created_at=inv_date,
            updated_at=inv_date + timedelta(hours=4),
        )
        session.add(exc)
        session.flush()

        session.add(
            AuditEvent(
                id=f"AUD-DET-{idx}",
                case_id=case_id,
                event_type="exception_detected",
                actor="system_matcher",
                payload_json={
                    "primary_type": match_res.primary_type,
                    "finding_count": len(match_res.findings),
                },
                created_at=inv_date,
            )
        )

        if is_hist:
            action_map = {
                "rate_variance": "recommend_approve",
                "missing_grn": "request_information",
                "possible_duplicate": "reject_duplicate",
                "extra_charge": "recommend_approve",
                "tax_discrepancy": "escalate",
                "deadline_risk": "prioritise_payment_review",
            }
            dec = Decision(
                id=f"DEC-HIST-{idx}",
                case_id=case_id,
                proposal_id=None,
                reviewer_id="REV-PN",
                policy_version=current_policy.version if idx > 4 else old_policy.version,
                action=action_map.get(match_res.primary_type, "escalate"),
                reason=(
                    f"Verified historical resolution for {vendor_specs[vendor_idx][1]} "
                    f"({scenario})."
                ),
                verified_outcome="confirmed_valid",
                idempotency_key=f"seed-hist-{idx}",
                created_at=inv_date + timedelta(days=1),
            )
            session.add(dec)

    session.commit()
    return {
        "vendors": len(vendor_specs),
        "historical_cases": hist_count,
        "operational_cases": op_count,
    }
