from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta

from sqlmodel import Session, select

from app.core.tenant import set_tenant_context
from app.models.entities import (
    ExceptionCase,
    GoodsReceiptNote,
    GRNItem,
    Invoice,
    InvoiceItem,
    POItem,
    PurchaseOrder,
    Vendor,
)

MONTH_DAYS = [(4, 30), (5, 31), (6, 30), (7, 31), (8, 31), (9, 30), (10, 31), (11, 30), (12, 16)]


def _pick_demo_date(rng: random.Random, uci_profile: dict) -> datetime:
    m_weights = uci_profile.get("monthly_row_counts", {})
    weights = [float(m_weights.get(str(m), 35000)) for m, _ in MONTH_DAYS]
    m, max_d = rng.choices(MONTH_DAYS, weights=weights, k=1)[0]
    d = rng.randint(1, max_d)
    return datetime(2026, m, d, rng.randint(9, 17), rng.randint(0, 59), tzinfo=UTC)


def ensure_procurement_and_exceptions(
    session: Session,
    *,
    org_id: str,
    vendors: list[Vendor],
    skus: list[dict],
    uci_profile: dict,
    po_count: int,
    grn_target: int,
    inv_count: int,
    exc_target: int,
    admin_user_id: str,
    rng: random.Random,
) -> dict[str, object]:
    """Seed POs, GRNs, supplier invoices, and matching-derived exception cases."""
    set_tenant_context(session, org_id)
    existing_pos = {
        p.id: p
        for p in session.exec(select(PurchaseOrder).where(PurchaseOrder.org_id == org_id)).all()
    }
    existing_invs = {
        i.id: i for i in session.exec(select(Invoice).where(Invoice.org_id == org_id)).all()
    }
    if len(existing_pos) >= po_count and len(existing_invs) >= inv_count:
        invs = list(existing_invs.values())
        excs = session.exec(select(ExceptionCase).where(ExceptionCase.org_id == org_id)).all()
        return {"pos": list(existing_pos.values()), "invoices": invs, "exceptions": excs}

    active_vendors = [v for v in vendors if v.active] or vendors
    warehouses = ["Hyderabad Hub", "Bengaluru Hub", "Vijayawada Hub", "Pune Hub"]
    departments = ["warehouse", "operations", "it", "facilities", "logistics"]
    cost_centers = ["CC-HYD", "CC-BLR", "CC-VJA", "CC-PNQ"]

    tag = org_id[-4:].upper()
    pos: list[PurchaseOrder] = []
    po_items_map: dict[str, list[POItem]] = {}

    for idx in range(1, po_count + 1):
        pid = f"PO-{tag}-{idx:05d}"
        if pid in existing_pos:
            pos.append(existing_pos[pid])
            continue
        vendor = rng.choice(active_vendors)
        dt = _pick_demo_date(rng, uci_profile)
        n_lines = rng.choice([2, 3, 4, 5, 6])
        chosen_skus = rng.sample(skus, k=n_lines)
        po_status = (
            "cancelled"
            if idx % 35 == 0
            else (
                "issued"
                if idx % 18 == 0
                else ("partially_received" if idx % 7 == 0 else "received")
            )
        )
        subtotal = 0
        items: list[POItem] = []
        for l_idx, sku in enumerate(chosen_skus, start=1):
            qty = rng.choice([2, 3, 4, 5, 6, 8, 10])
            price = min(4500_00, int(sku["base_price_paise"] * rng.uniform(0.95, 1.08)))
            subtotal += qty * price
            items.append(
                POItem(
                    id=f"POI-{tag}-{idx:05d}-{l_idx}",
                    org_id=org_id,
                    po_id=pid,
                    line_ref=f"L{l_idx}",
                    description=sku["description"],
                    uom=sku["uom"],
                    ordered_qty=qty,
                    received_qty=0,
                    unit_price_paise=price,
                    discount_paise=0,
                    tax_bps=sku["gst_bps"],
                )
            )
        tax_paise = int(round(subtotal * 0.18))
        po = PurchaseOrder(
            id=pid,
            org_id=org_id,
            vendor_id=vendor.id,
            po_number=f"PO/26-27/{idx:05d}",
            status=po_status,
            currency="INR",
            discount_paise=0,
            tax_paise=tax_paise,
            total_paise=subtotal + tax_paise,
            expected_delivery_date=dt + timedelta(days=7),
            notes=f"Synthetic B2B procurement order ({warehouses[idx % 4]}) [DEMO]",
            revision_number=1,
            issued_at=dt,
            issued_by_user_id=admin_user_id,
            created_at=dt,
            updated_at=dt,
        )
        session.add(po)
        session.flush()
        for it in items:
            session.add(it)
        pos.append(po)
        po_items_map[pid] = items
        if idx % 100 == 0:
            session.commit()
            set_tenant_context(session, org_id)

    session.commit()
    set_tenant_context(session, org_id)

    # Generate GRNs (~750 for standard) including multi-GRN & rejected qtys
    grn_idx = 0
    for po in pos:
        if po.status in ("cancelled", "issued"):
            continue
        p_items = po_items_map.get(po.id, [])
        if not p_items:
            continue
        splits = 2 if (grn_idx < grn_target - len(pos) // 2 and po.status == "received") else 1
        for s_num in range(1, splits + 1):
            if grn_idx >= grn_target:
                break
            grn_idx += 1
            gid = f"GRN-{tag}-{grn_idx:05d}"
            g_dt = (po.issued_at or po.created_at) + timedelta(days=rng.randint(2, 6) + s_num)
            if g_dt > datetime(2026, 12, 16, 23, 59, tzinfo=UTC):
                g_dt = datetime(2026, 12, 16, 12, 0, tzinfo=UTC)
            grn = GoodsReceiptNote(
                id=gid,
                org_id=org_id,
                po_id=po.id,
                grn_number=f"GRN/26-27/{grn_idx:05d}",
                delivery_ref=f"DC-{grn_idx:05d}",
                warehouse_location=warehouses[grn_idx % 4],
                verification_status="verified",
                notes="Synthetic warehouse receipt [DEMO]",
                accepted_date=g_dt,
                created_at=g_dt,
            )
            session.add(grn)
            session.flush()
            for it in p_items:
                if po.status == "partially_received":
                    rec = max(1, it.ordered_qty // 2)
                elif splits == 2:
                    rec = (
                        it.ordered_qty // 2
                        if s_num == 1
                        else (it.ordered_qty - it.ordered_qty // 2)
                    )
                else:
                    rec = it.ordered_qty
                rej = 1 if (grn_idx % 25 == 0 and rec > 2) else 0
                it.received_qty += max(0, rec - rej)
                session.add(it)
                session.add(
                    GRNItem(
                        id=f"GRNI-{tag}-{grn_idx:05d}-{it.line_ref}",
                        org_id=org_id,
                        grn_id=gid,
                        line_ref=it.line_ref,
                        received_qty=max(0, rec - rej),
                        rejected_qty=rej,
                    )
                )
        if grn_idx % 120 == 0:
            session.commit()
            set_tenant_context(session, org_id)

    session.commit()
    set_tenant_context(session, org_id)

    # Generate Supplier Invoices (~900) + ExceptionCases (~180)
    exc_types = [
        "rate_variance",
        "quantity_variance",
        "missing_grn",
        "possible_duplicate",
        "extra_charge",
        "tax_discrepancy",
        "partial_delivery_mismatch",
        "conflicting_precedent",
        "policy_change",
        "unsupported_document",
    ]
    exc_statuses = ["open", "awaiting_info", "in_review", "approved", "rejected", "escalated"]

    invoices: list[Invoice] = []
    exceptions: list[ExceptionCase] = []
    non_cancelled_pos = [p for p in pos if p.status != "cancelled"]

    for idx in range(1, inv_count + 1):
        iid = f"INV-AP-{tag}-{idx:05d}"
        if iid in existing_invs:
            invoices.append(existing_invs[iid])
            continue
        is_direct = idx % 10 == 0
        po = None if is_direct else non_cancelled_pos[(idx - 1) % len(non_cancelled_pos)]
        vendor_id = po.vendor_id if po else rng.choice(active_vendors).id
        inv_dt = (
            (po.issued_at or po.created_at) + timedelta(days=rng.randint(3, 10))
            if po
            else _pick_demo_date(rng, uci_profile)
        )
        if inv_dt > datetime(2026, 12, 16, 23, 59, tzinfo=UTC):
            inv_dt = datetime(2026, 12, 15, 16, 0, tzinfo=UTC)
        due_dt = inv_dt + timedelta(days=rng.choice([15, 30, 45]))

        create_exc = len(exceptions) < exc_target and idx % max(2, inv_count // exc_target) == 0
        p_items = po_items_map.get(po.id, []) if po else []
        if not p_items:
            chosen = rng.sample(skus, k=rng.choice([2, 3]))
            line_specs = [
                (
                    f"L{k}",
                    s["description"],
                    rng.choice([2, 4, 6]),
                    min(4500_00, s["base_price_paise"]),
                    0,
                )
                for k, s in enumerate(chosen, start=1)
            ]
        else:
            line_specs = [
                (it.line_ref, it.description, it.ordered_qty, it.unit_price_paise, 0)
                for it in p_items
            ]

        exc_kind = exc_types[len(exceptions) % len(exc_types)] if create_exc else None
        if exc_kind == "rate_variance" and line_specs:
            lref, desc, qty, price, ec = line_specs[0]
            line_specs[0] = (lref, desc, qty, int(price * 1.12), ec)
        elif exc_kind == "quantity_variance" and line_specs:
            lref, desc, qty, price, ec = line_specs[0]
            line_specs[0] = (lref, desc, qty + 3, price, ec)
        elif exc_kind == "extra_charge" and line_specs:
            lref, desc, qty, price, _ = line_specs[0]
            line_specs[0] = (lref, desc, qty, price, 4500_00)

        subtotal = sum(q * p + ec for _, _, q, p, ec in line_specs)
        tax_paise = int(round(subtotal * 0.18))
        if exc_kind == "tax_discrepancy":
            tax_paise += 1800_00
        total_paise = subtotal + tax_paise

        note_type = (
            "credit_note" if idx % 45 == 0 else ("debit_note" if idx % 60 == 0 else "standard")
        )
        inv_num = f"SUP/26-27/{idx:05d}"
        inv = Invoice(
            id=iid,
            org_id=org_id,
            vendor_id=vendor_id,
            po_id=po.id if po else None,
            invoice_number=inv_num,
            normalized_invoice_number=inv_num.lower(),
            invoice_date=inv_dt,
            due_date=due_dt,
            currency="INR",
            discount_paise=0,
            subtotal_paise=subtotal,
            tax_paise=tax_paise,
            total_paise=total_paise,
            source_type="document" if idx % 3 == 0 else "manual",
            extraction_status="verified",
            verification_status="verified",
            tax_review_status="approved_synthetic_demo",
            exception_status="open" if create_exc else "none",
            approval_status="not_submitted",
            posting_status="unposted",
            payment_status="unpaid",
            settlement_status="unsettled",
            approved_amount_paise=0,
            department=departments[idx % len(departments)],
            cost_center=cost_centers[idx % len(cost_centers)],
            note_type=note_type,
            created_at=inv_dt,
        )
        session.add(inv)
        session.flush()
        for lref, desc, qty, price, ec in line_specs:
            session.add(
                InvoiceItem(
                    id=f"INVI-{tag}-{idx:05d}-{lref}",
                    org_id=org_id,
                    invoice_id=iid,
                    line_ref=lref,
                    description=desc,
                    qty=qty,
                    unit_price_paise=price,
                    extra_charge_paise=ec,
                    tax_paise=int(round((qty * price + ec) * 0.18)),
                )
            )
        invoices.append(inv)

        if create_exc and exc_kind is not None:
            est = exc_statuses[len(exceptions) % len(exc_statuses)]
            exc = ExceptionCase(
                id=f"EXC-{tag}-{len(exceptions) + 1:04d}",
                org_id=org_id,
                invoice_id=iid,
                vendor_id=vendor_id,
                primary_type=exc_kind,
                findings_json=[
                    {
                        "type": exc_kind,
                        "severity": "high"
                        if exc_kind in ("possible_duplicate", "missing_grn")
                        else "medium",
                        "message": (
                            f"Detected {exc_kind.replace('_', ' ')} on {inv_num} "
                            f"({po.po_number if po else 'Direct Expense'})"
                        ),
                        "po_id": po.id if po else None,
                    }
                ],
                severity="high" if exc_kind in ("possible_duplicate", "missing_grn") else "medium",
                status=est,
                created_at=inv_dt,
                updated_at=inv_dt,
            )
            session.add(exc)
            exceptions.append(exc)

        if idx % 100 == 0:
            session.commit()
            set_tenant_context(session, org_id)

    session.commit()
    set_tenant_context(session, org_id)
    return {"pos": pos, "invoices": invoices, "exceptions": exceptions}
