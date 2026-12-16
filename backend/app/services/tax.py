from __future__ import annotations

import csv
import io
import re
import uuid
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlmodel import Session, select

from app.core.demo import require_synthetic_demo_org
from app.core.errors import AppError
from app.models.entities import (
    AuditEvent,
    CompliancePeriod,
    HSNClassification,
    InputTaxCredit,
    Invoice,
    InvoiceItem,
    OrgTaxRegistration,
    RegulatorySource,
    SACClassification,
    TaxCalculation,
    TaxCalculationLine,
    TaxCategory,
    TaxCertificate,
    TaxLiability,
    TaxRate,
    TaxReconciliationRecord,
    TaxRegime,
    TaxRuleVersion,
    TDSDeduction,
    Vendor,
)

PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
GSTIN_RE = re.compile(r"^([0-9]{2})([A-Z]{5}[0-9]{4}[A-Z])([1-9A-Z])Z([0-9A-Z])$")
GSTIN_CHARSET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

VALID_STATE_CODES = {f"{i:02d}" for i in range(1, 39)} | {"97", "99"}
UTGST_ONLY_STATES = {"04", "26", "31", "35", "38"}  # Chandigarh, DNH&DD, Lakshadweep, A&N, Ladakh


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _round_paise(val: Decimal) -> int:
    return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _bps_tax(base_paise: int, bps: int) -> int:
    if base_paise <= 0 or bps <= 0:
        return 0
    return _round_paise((Decimal(base_paise) * Decimal(bps)) / Decimal(10000))


def _extract_base_from_inclusive(total_paise: int, total_bps: int) -> tuple[int, int]:
    if total_paise <= 0 or total_bps <= 0:
        return max(0, total_paise), 0
    base = _round_paise((Decimal(total_paise) * Decimal(10000)) / Decimal(10000 + total_bps))
    return base, total_paise - base


def validate_pan(pan: str) -> bool:
    return bool(PAN_RE.match(pan.strip().upper()))


def compute_gstin_check_digit(gstin_14: str) -> str:
    factor = 1
    total = 0
    for ch in gstin_14.upper():
        code_point = GSTIN_CHARSET.index(ch)
        product = code_point * factor
        factor = 2 if factor == 1 else 1
        total += (product // 36) + (product % 36)
    remainder = total % 36
    return GSTIN_CHARSET[(36 - remainder) % 36]


def validate_gstin(gstin: str) -> tuple[bool, str]:
    clean = gstin.strip().upper()
    m = GSTIN_RE.match(clean)
    if not m:
        return False, "GSTIN must match 15-character Indian GSTIN format."
    state_code = m.group(1)
    if state_code not in VALID_STATE_CODES:
        return False, f"Invalid GSTIN state code: {state_code}."
    expected = compute_gstin_check_digit(clean[:14])
    if clean[14] != expected:
        return False, f"Invalid GSTIN checksum (expected {expected}, got {clean[14]})."
    return True, state_code


def fiscal_year_for_date(d: date) -> str:
    if d.month >= 4:
        return f"FY{d.year}-{(d.year + 1) % 100:02d}"
    return f"FY{d.year - 1}-{d.year % 100:02d}"


def _audit(
    session: Session,
    *,
    org_id: str,
    actor: str,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any] | None = None,
) -> None:
    session.add(
        AuditEvent(
            id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
            org_id=org_id,
            actor=actor,
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_json=payload or {},
        )
    )


def seed_default_indian_tax_rules(
    session: Session,
    org_id: str,
    actor_user_id: str,
) -> dict[str, int]:
    """Idempotently seed official GST & TDS rule versions (1961 & 2025 IT Acts)."""
    existing_regimes = session.exec(select(TaxRegime).where(TaxRegime.org_id == org_id)).all()
    if existing_regimes:
        return {"regimes": 0, "rules": 0}

    now = _utc_now()
    src_it_1961 = RegulatorySource(
        id=f"RSRC-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        source_url="https://www.incometax.gov.in/",
        legislation_ref="Income-tax Act, 1961 (Chapter XVII-B: Sec 194C/194H/194I/194J/194Q)",
        effective_date=date(2017, 7, 1),
        expiry_date=date(2026, 3, 31),
        transaction_category="tds_non_salary",
        last_verified_date=date(2026, 12, 16),
        professional_review_status="pending_ca_review",
        notes="Applies to credit/payment trigger events on or before 2026-03-31 (Form 26Q).",
    )
    src_it_2025 = RegulatorySource(
        id=f"RSRC-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        source_url="https://www.incometax.gov.in/",
        legislation_ref="Income-tax Act, 2025 (Section 393(1)/(2)/(3), TRACES Codes, Form 140/144)",
        effective_date=date(2026, 4, 1),
        expiry_date=None,
        transaction_category="tds_non_salary",
        last_verified_date=date(2026, 12, 16),
        professional_review_status="pending_ca_review",
        notes="Applies to credit/payment trigger events on or after 2026-04-01.",
    )
    src_gst = RegulatorySource(
        id=f"RSRC-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        source_url="https://cbic-gst.gov.in/",
        legislation_ref="CGST/SGST/IGST Act 2017, Notif 13/2017-CT(R) (RCM), Sec 17(5) ITC",
        effective_date=date(2017, 7, 1),
        expiry_date=None,
        transaction_category="gst_inward_supply",
        last_verified_date=date(2026, 12, 16),
        professional_review_status="pending_ca_review",
        notes="Verify HSN/SAC schedules and Sec 17(5) blocked credits with CA.",
    )
    session.add_all([src_it_1961, src_it_2025, src_gst])

    reg_gst = TaxRegime(
        id=f"REG-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        code="gst_2017",
        name="GST Act 2017 (CGST/SGST/UTGST/IGST)",
        tax_domain="gst",
        effective_from=date(2017, 7, 1),
    )
    reg_1961 = TaxRegime(
        id=f"REG-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        code="it_act_1961",
        name="Income-tax Act, 1961",
        tax_domain="tds",
        effective_from=date(2017, 7, 1),
        effective_to=date(2026, 3, 31),
    )
    reg_2025 = TaxRegime(
        id=f"REG-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        code="it_act_2025",
        name="Income-tax Act, 2025 (Sec 393)",
        tax_domain="tds",
        effective_from=date(2026, 4, 1),
    )
    session.add_all([reg_gst, reg_1961, reg_2025])

    cat_defs = [
        ("GST_STANDARD", "Standard Taxable Supply", "gst"),
        ("GST_RCM", "Reverse Charge Mechanism (Notif 13/2017)", "gst"),
        ("TDS_CONTRACTOR", "Payments to Contractors", "tds"),
        ("TDS_TECHNICAL", "Fees for Technical Services", "tds"),
        ("TDS_PROFESSIONAL", "Fees for Professional Services", "tds"),
        ("TDS_RENT_PLANT", "Rent - Plant & Machinery", "tds"),
        ("TDS_RENT_PROPERTY", "Rent - Land & Building", "tds"),
        ("TDS_COMMISSION", "Commission or Brokerage", "tds"),
        ("TDS_GOODS_PURCHASE", "Purchase of Goods", "tds"),
    ]
    cats: dict[str, TaxCategory] = {}
    for code, name, dom in cat_defs:
        c = TaxCategory(
            id=f"CAT-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            code=code,
            name=name,
            tax_domain=dom,
        )
        cats[code] = c
        session.add(c)
    session.flush()

    tds_rules = [
        # (cat_code, regime, src, sec, traces, form, eff_from, eff_to, single, ann, ind, other)
        (
            "TDS_CONTRACTOR",
            reg_1961,
            src_it_1961,
            "194C",
            "94C",
            "26Q",
            date(2017, 7, 1),
            date(2026, 3, 31),
            3000000,
            10000000,
            100,
            200,
        ),
        (
            "TDS_CONTRACTOR",
            reg_2025,
            src_it_2025,
            "393(1)-T6(i)",
            "1017",
            "140",
            date(2026, 4, 1),
            None,
            3000000,
            10000000,
            100,
            200,
        ),
        (
            "TDS_TECHNICAL",
            reg_1961,
            src_it_1961,
            "194J(a)",
            "94J",
            "26Q",
            date(2017, 7, 1),
            date(2026, 3, 31),
            0,
            3000000,
            200,
            200,
        ),
        (
            "TDS_TECHNICAL",
            reg_2025,
            src_it_2025,
            "393(1)-FTS(Tech)",
            "1021",
            "140",
            date(2026, 4, 1),
            None,
            0,
            3000000,
            200,
            200,
        ),
        (
            "TDS_PROFESSIONAL",
            reg_1961,
            src_it_1961,
            "194J(b)",
            "94J",
            "26Q",
            date(2017, 7, 1),
            date(2026, 3, 31),
            0,
            3000000,
            1000,
            1000,
        ),
        (
            "TDS_PROFESSIONAL",
            reg_2025,
            src_it_2025,
            "393(1)-FTS(Prof)",
            "1022",
            "140",
            date(2026, 4, 1),
            None,
            0,
            3000000,
            1000,
            1000,
        ),
        (
            "TDS_RENT_PLANT",
            reg_1961,
            src_it_1961,
            "194I(a)",
            "94I",
            "26Q",
            date(2017, 7, 1),
            date(2026, 3, 31),
            0,
            24000000,
            200,
            200,
        ),
        (
            "TDS_RENT_PLANT",
            reg_2025,
            src_it_2025,
            "393(1)-T2(i)",
            "1008",
            "140",
            date(2026, 4, 1),
            None,
            0,
            24000000,
            200,
            200,
        ),
        (
            "TDS_RENT_PROPERTY",
            reg_1961,
            src_it_1961,
            "194I(b)",
            "94I",
            "26Q",
            date(2017, 7, 1),
            date(2026, 3, 31),
            0,
            24000000,
            1000,
            1000,
        ),
        (
            "TDS_RENT_PROPERTY",
            reg_2025,
            src_it_2025,
            "393(1)-T2(ii)",
            "1008",
            "140",
            date(2026, 4, 1),
            None,
            0,
            24000000,
            1000,
            1000,
        ),
        (
            "TDS_COMMISSION",
            reg_1961,
            src_it_1961,
            "194H",
            "94H",
            "26Q",
            date(2017, 7, 1),
            date(2026, 3, 31),
            0,
            2000000,
            200,
            200,
        ),
        (
            "TDS_COMMISSION",
            reg_2025,
            src_it_2025,
            "393(1)-T1(ii)",
            "1006",
            "140",
            date(2026, 4, 1),
            None,
            0,
            2000000,
            200,
            200,
        ),
        (
            "TDS_GOODS_PURCHASE",
            reg_1961,
            src_it_1961,
            "194Q",
            "94Q",
            "26Q",
            date(2021, 7, 1),
            date(2026, 3, 31),
            0,
            500000000,
            10,
            10,
        ),
        (
            "TDS_GOODS_PURCHASE",
            reg_2025,
            src_it_2025,
            "393(1)-T8(ii)",
            "1035",
            "140",
            date(2026, 4, 1),
            None,
            0,
            500000000,
            10,
            10,
        ),
    ]

    rule_count = 0
    for (
        cat_code,
        reg,
        src,
        sec,
        traces,
        form,
        eff_from,
        eff_to,
        single_p,
        ann_p,
        ind_bps,
        oth_bps,
    ) in tds_rules:
        rv = TaxRuleVersion(
            id=f"TRV-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            regime_id=reg.id,
            category_id=cats[cat_code].id,
            regulatory_source_id=src.id,
            version_number=1,
            section_code=sec,
            traces_payment_code=traces,
            return_form=form,
            description=f"{cats[cat_code].name} ({sec})",
            effective_from=eff_from,
            effective_to=eff_to,
            status="active",
            single_txn_threshold_paise=single_p,
            annual_threshold_paise=ann_p,
            higher_rate_no_pan_bps=2000,
            created_by_user_id=actor_user_id,
            activated_by_user_id=actor_user_id,
            activated_at=now,
        )
        session.add(rv)
        session.flush()
        session.add(
            TaxRate(
                id=f"TRT-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                rule_version_id=rv.id,
                component_code="TDS_IND_HUF",
                rate_bps=ind_bps,
            )
        )
        session.add(
            TaxRate(
                id=f"TRT-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                rule_version_id=rv.id,
                component_code="TDS_OTHER",
                rate_bps=oth_bps,
            )
        )
        rule_count += 1

    # Seed GST standard & RCM rules
    for cat_code, sec, is_rcm in [
        ("GST_STANDARD", "CGST-Sec9(1)", False),
        ("GST_RCM", "CGST-Sec9(3)-Notif13/2017", True),
    ]:
        rv = TaxRuleVersion(
            id=f"TRV-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            regime_id=reg_gst.id,
            category_id=cats[cat_code].id,
            regulatory_source_id=src_gst.id,
            version_number=1,
            section_code=sec,
            return_form="GSTR-3B",
            description=cats[cat_code].name,
            effective_from=date(2017, 7, 1),
            status="active",
            is_rcm=is_rcm,
            created_by_user_id=actor_user_id,
            activated_by_user_id=actor_user_id,
            activated_at=now,
        )
        session.add(rv)
        rule_count += 1

    # Seed common HSN & SAC classifications
    hsn_rows = [
        (
            "8471",
            "Automatic data processing machines & IT hardware",
            "standard",
            1800,
            0,
            False,
            False,
        ),
        ("4901", "Printed books, brochures, leaflets", "exempt", 0, 0, False, False),
        ("2710", "Petroleum oils (Non-GST supply)", "non_gst", 0, 0, False, False),
        ("8703", "Motor cars (Blocked ITC u/s 17(5))", "standard", 2800, 100, False, True),
    ]
    for code, desc, gcat, rate, cess, rcm, blk in hsn_rows:
        session.add(
            HSNClassification(
                id=f"HSN-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                code=code,
                description=desc,
                gst_category=gcat,
                gst_rate_bps=rate,
                cess_bps=cess,
                is_rcm_applicable=rcm,
                is_itc_blocked_17_5=blk,
                effective_from=date(2017, 7, 1),
            )
        )

    sac_rows = [
        (
            "998314",
            "IT design, consulting & software development",
            "standard",
            1800,
            0,
            False,
            False,
        ),
        ("996511", "Goods Transport Agency (GTA) - RCM 5%", "standard", 500, 0, True, False),
        (
            "998211",
            "Legal advisory services by advocate - RCM 18%",
            "standard",
            1800,
            0,
            True,
            False,
        ),
        (
            "996331",
            "Outdoor catering services (Blocked ITC u/s 17(5))",
            "standard",
            500,
            0,
            False,
            True,
        ),
    ]
    for code, desc, gcat, rate, cess, rcm, blk in sac_rows:
        session.add(
            SACClassification(
                id=f"SAC-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                code=code,
                description=desc,
                gst_category=gcat,
                gst_rate_bps=rate,
                cess_bps=cess,
                is_rcm_applicable=rcm,
                is_itc_blocked_17_5=blk,
                effective_from=date(2017, 7, 1),
            )
        )

    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="tax.rules_bootstrapped",
        entity_type="tax_regime",
        entity_id=org_id,
        payload={"rule_count": rule_count},
    )
    return {"regimes": 3, "rules": rule_count}


def create_org_tax_registration(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    location_name: str,
    gstin: str,
    pan_masked: str = "",
    tan: str = "",
    is_primary: bool = False,
    composition_scheme: bool = False,
) -> OrgTaxRegistration:
    ok, state_or_err = validate_gstin(gstin)
    if not ok:
        raise AppError(422, "INVALID_GSTIN", state_or_err)
    clean_gstin = gstin.strip().upper()
    dup = session.exec(
        select(OrgTaxRegistration).where(
            OrgTaxRegistration.org_id == org_id, OrgTaxRegistration.gstin == clean_gstin
        )
    ).first()
    if dup is not None:
        raise AppError(409, "DUPLICATE_GSTIN", f"GSTIN {clean_gstin} is already registered.")
    if is_primary:
        for old in session.exec(
            select(OrgTaxRegistration).where(
                OrgTaxRegistration.org_id == org_id,
                OrgTaxRegistration.is_primary == True,  # noqa: E712
            )
        ).all():
            old.is_primary = False
            session.add(old)
    reg = OrgTaxRegistration(
        id=f"OTR-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        location_name=location_name.strip(),
        gstin=clean_gstin,
        state_code=state_or_err,
        is_union_territory=state_or_err in UTGST_ONLY_STATES,
        is_primary=is_primary,
        pan_masked=pan_masked.strip().upper(),
        tan=tan.strip().upper(),
        composition_scheme=composition_scheme,
        active=True,
    )
    session.add(reg)
    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="tax.registration_created",
        entity_type="org_tax_registration",
        entity_id=reg.id,
        payload={"gstin": reg.gstin, "state_code": reg.state_code},
    )
    return reg


def create_draft_tax_rule(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    regime_id: str,
    category_id: str,
    regulatory_source_id: str,
    section_code: str,
    effective_from: date,
    effective_to: date | None,
    description: str,
    traces_payment_code: str | None = None,
    return_form: str | None = None,
    is_rcm: bool = False,
    is_itc_blocked_17_5: bool = False,
    single_txn_threshold_paise: int = 0,
    annual_threshold_paise: int = 0,
    higher_rate_no_pan_bps: int = 2000,
    rates: list[dict[str, Any]] | None = None,
) -> TaxRuleVersion:
    if effective_to and effective_to < effective_from:
        raise AppError(
            422, "INVALID_EFFECTIVE_RANGE", "effective_to cannot precede effective_from."
        )

    existing = session.exec(
        select(TaxRuleVersion).where(
            TaxRuleVersion.org_id == org_id,
            TaxRuleVersion.category_id == category_id,
            TaxRuleVersion.regime_id == regime_id,
        )
    ).all()
    next_ver = max((r.version_number for r in existing), default=0) + 1

    rv = TaxRuleVersion(
        id=f"TRV-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        regime_id=regime_id,
        category_id=category_id,
        regulatory_source_id=regulatory_source_id,
        version_number=next_ver,
        section_code=section_code.strip(),
        traces_payment_code=traces_payment_code,
        return_form=return_form,
        description=description.strip(),
        effective_from=effective_from,
        effective_to=effective_to,
        status="draft",
        is_rcm=is_rcm,
        is_itc_blocked_17_5=is_itc_blocked_17_5,
        single_txn_threshold_paise=single_txn_threshold_paise,
        annual_threshold_paise=annual_threshold_paise,
        higher_rate_no_pan_bps=higher_rate_no_pan_bps,
        created_by_user_id=actor_user_id,
    )
    session.add(rv)
    session.flush()
    for rt in rates or []:
        session.add(
            TaxRate(
                id=f"TRT-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                rule_version_id=rv.id,
                component_code=str(rt["component_code"]),
                rate_bps=int(rt.get("rate_bps", 0)),
                cess_bps=int(rt.get("cess_bps", 0)),
            )
        )
    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="tax_rule.draft_created",
        entity_type="tax_rule_version",
        entity_id=rv.id,
        payload={"section_code": rv.section_code, "version": rv.version_number},
    )
    return rv


def transition_tax_rule(
    session: Session,
    *,
    org_id: str,
    rule_id: str,
    actor_user_id: str,
    action: str,
) -> TaxRuleVersion:
    rv = session.exec(
        select(TaxRuleVersion).where(TaxRuleVersion.org_id == org_id, TaxRuleVersion.id == rule_id)
    ).first()
    if rv is None:
        raise AppError(404, "TAX_RULE_NOT_FOUND", "Tax rule version not found.")

    if action == "review":
        if rv.status != "draft":
            raise AppError(409, "INVALID_RULE_TRANSITION", "Only draft rules can be reviewed.")
        if rv.created_by_user_id == actor_user_id:
            raise AppError(
                403,
                "MAKER_CHECKER_VIOLATION",
                "Maker-checker policy requires a different reviewer from the rule creator.",
            )
        rv.status = "reviewed"
        rv.reviewed_by_user_id = actor_user_id
    elif action == "activate":
        if rv.status not in {"draft", "reviewed"}:
            raise AppError(409, "INVALID_RULE_TRANSITION", f"Cannot activate {rv.status} rule.")
        if rv.created_by_user_id == actor_user_id:
            raise AppError(
                403,
                "MAKER_CHECKER_VIOLATION",
                "Maker-checker policy prohibits self-activating a tax rule you created.",
            )
        # Check for overlapping active rule in same category + regime
        overlaps = session.exec(
            select(TaxRuleVersion).where(
                TaxRuleVersion.org_id == org_id,
                TaxRuleVersion.category_id == rv.category_id,
                TaxRuleVersion.regime_id == rv.regime_id,
                TaxRuleVersion.status == "active",
                TaxRuleVersion.id != rv.id,
            )
        ).all()
        for ov in overlaps:
            ov_end = ov.effective_to or date(9999, 12, 31)
            new_end = rv.effective_to or date(9999, 12, 31)
            if ov.effective_from <= new_end and ov_end >= rv.effective_from:
                raise AppError(
                    409,
                    "OVERLAPPING_ACTIVE_TAX_RULE",
                    f"Overlaps active rule {ov.id} ({ov.section_code}); supersede it first.",
                )
        rv.status = "active"
        rv.activated_by_user_id = actor_user_id
        rv.activated_at = _utc_now()
    elif action == "supersede":
        if rv.status != "active":
            raise AppError(409, "INVALID_RULE_TRANSITION", "Only active rules can be superseded.")
        rv.status = "superseded"
    else:
        raise AppError(422, "INVALID_ACTION", f"Unsupported tax rule action: {action}")

    session.add(rv)
    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type=f"tax_rule.{action}",
        entity_type="tax_rule_version",
        entity_id=rv.id,
        payload={"status": rv.status},
    )
    return rv


def _lookup_hsn_sac(
    session: Session,
    org_id: str,
    code: str,
    eff_date: date,
) -> tuple[HSNClassification | SACClassification | None, str]:
    clean = code.strip()
    if not clean:
        return None, ""
    hsn = session.exec(
        select(HSNClassification).where(
            HSNClassification.org_id == org_id,
            HSNClassification.code == clean,
            HSNClassification.effective_from <= eff_date,
        )
    ).all()
    valid_hsn = [h for h in hsn if h.effective_to is None or h.effective_to >= eff_date]
    if valid_hsn:
        return valid_hsn[0], "HSN"
    sac = session.exec(
        select(SACClassification).where(
            SACClassification.org_id == org_id,
            SACClassification.code == clean,
            SACClassification.effective_from <= eff_date,
        )
    ).all()
    valid_sac = [s for s in sac if s.effective_to is None or s.effective_to >= eff_date]
    if valid_sac:
        return valid_sac[0], "SAC"
    return None, ""


def calculate_invoice_gst(
    session: Session,
    *,
    org_id: str,
    invoice_id: str,
    actor_user_id: str,
    hsn_sac_code: str | None = None,
    place_of_supply_state: str | None = None,
    pricing_mode: str = "exclusive",
    is_reverse_charge: bool | None = None,
    is_itc_blocked_17_5: bool | None = None,
    line_discounts_paise: dict[str, int] | None = None,
) -> TaxCalculation:
    if pricing_mode not in {"exclusive", "inclusive"}:
        raise AppError(422, "INVALID_PRICING_MODE", "pricing_mode must be exclusive or inclusive.")

    inv = session.exec(
        select(Invoice).where(Invoice.org_id == org_id, Invoice.id == invoice_id)
    ).first()
    if inv is None:
        raise AppError(404, "INVOICE_NOT_FOUND", "Invoice not found.")
    vendor = session.exec(
        select(Vendor).where(Vendor.org_id == org_id, Vendor.id == inv.vendor_id)
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", "Vendor not found.")

    eff_date = inv.invoice_date.date()
    findings: list[dict[str, str]] = []

    supplier_state = ""
    if vendor.gstin:
        ok, st = validate_gstin(vendor.gstin)
        if ok:
            supplier_state = st
        else:
            findings.append({"code": "INVALID_VENDOR_GSTIN", "message": st})
    else:
        findings.append({"code": "MISSING_VENDOR_GSTIN", "message": "Vendor GSTIN is missing."})

    pos_state = (place_of_supply_state or "").strip()
    if not pos_state:
        primary_reg = session.exec(
            select(OrgTaxRegistration).where(
                OrgTaxRegistration.org_id == org_id,
                OrgTaxRegistration.active == True,  # noqa: E712
            )
        ).first()
        if primary_reg:
            pos_state = primary_reg.state_code
    if not pos_state or pos_state not in VALID_STATE_CODES:
        findings.append(
            {
                "code": "MISSING_PLACE_OF_SUPPLY",
                "message": (
                    "Place of supply state code missing or invalid; specialist review required."
                ),
            }
        )

    classification, cls_kind = _lookup_hsn_sac(session, org_id, hsn_sac_code or "", eff_date)
    if hsn_sac_code and classification is None:
        findings.append(
            {
                "code": "UNSUPPORTED_HSN_SAC",
                "message": (
                    f"HSN/SAC {hsn_sac_code} not found for {eff_date}; manual review required."
                ),
            }
        )

    if (
        classification is None
        or not pos_state
        or pos_state not in VALID_STATE_CODES
        or not supplier_state
    ):
        # Unsupported / missing statutory inputs -> do not invent tax
        calc = TaxCalculation(
            id=f"TCAL-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            invoice_id=inv.id,
            vendor_id=vendor.id,
            tax_domain="gst",
            regime_code="gst_2017",
            statutory_ref="UNSUPPORTED_REVIEW_REQUIRED",
            effective_date=eff_date,
            pricing_mode=pricing_mode,
            place_of_supply_state=pos_state,
            supplier_state=supplier_state,
            supply_type="unsupported",
            is_reverse_charge=bool(is_reverse_charge),
            taxable_base_paise=inv.subtotal_paise,
            vendor_reported_tax_paise=inv.tax_paise,
            difference_paise=-inv.tax_paise,
            explanation=(
                "Missing GSTIN, Place of Supply, or HSN/SAC classification; marked unsupported."
            ),
            validation_findings_json=findings,
            status="unsupported",
            created_by_user_id=actor_user_id,
        )
        session.add(calc)
        session.flush()
        return calc

    rcm = is_reverse_charge if is_reverse_charge is not None else classification.is_rcm_applicable
    blocked_17_5 = (
        is_itc_blocked_17_5
        if is_itc_blocked_17_5 is not None
        else classification.is_itc_blocked_17_5
    )

    gst_cat_name = "GST_RCM" if rcm else "GST_STANDARD"
    rule = session.exec(
        select(TaxRuleVersion)
        .join(TaxCategory, TaxCategory.id == TaxRuleVersion.category_id)
        .where(
            TaxRuleVersion.org_id == org_id,
            TaxRuleVersion.status == "active",
            TaxCategory.code == gst_cat_name,
        )
    ).first()

    items = list(
        session.exec(
            select(InvoiceItem).where(
                InvoiceItem.org_id == org_id, InvoiceItem.invoice_id == inv.id
            )
        ).all()
    )
    if not items:
        items = [
            InvoiceItem(
                id="SYNTH",
                org_id=org_id,
                invoice_id=inv.id,
                line_ref="1",
                description="Invoice summary",
                qty=1,
                unit_price_paise=inv.subtotal_paise,
            )
        ]

    if classification.gst_category in {"exempt", "nil_rated", "zero_rated", "non_gst"}:
        supply_type = classification.gst_category
    elif supplier_state == pos_state:
        supply_type = "union_territory" if pos_state in UTGST_ONLY_STATES else "intra_state"
    else:
        supply_type = "inter_state"

    total_base = 0
    total_cgst = 0
    total_sgst = 0
    total_utgst = 0
    total_igst = 0
    total_cess = 0
    calc_lines: list[TaxCalculationLine] = []

    calc_id = f"TCAL-{uuid.uuid4().hex[:10].upper()}"
    rate_bps = (
        classification.gst_rate_bps
        if supply_type not in {"exempt", "nil_rated", "zero_rated", "non_gst"}
        else 0
    )
    cess_bps = classification.cess_bps if rate_bps > 0 else 0

    for item in items:
        gross = item.qty * item.unit_price_paise + item.extra_charge_paise
        disc = (line_discounts_paise or {}).get(item.line_ref, 0)
        net_line = max(0, gross - disc)
        if pricing_mode == "inclusive" and rate_bps > 0:
            base_p, gst_p = _extract_base_from_inclusive(net_line, rate_bps + cess_bps)
            cess_p = _bps_tax(base_p, cess_bps)
            base_gst_p = max(0, gst_p - cess_p)
        else:
            base_p = net_line
            base_gst_p = _bps_tax(base_p, rate_bps)
            cess_p = _bps_tax(base_p, cess_bps)

        cgst_p = sgst_p = utgst_p = igst_p = 0
        if supply_type == "intra_state":
            half = _bps_tax(base_p, rate_bps // 2)
            cgst_p = half
            sgst_p = base_gst_p - half
        elif supply_type == "union_territory":
            half = _bps_tax(base_p, rate_bps // 2)
            cgst_p = half
            utgst_p = base_gst_p - half
        elif supply_type == "inter_state":
            igst_p = base_gst_p

        line_tax = cgst_p + sgst_p + utgst_p + igst_p + cess_p
        total_base += base_p
        total_cgst += cgst_p
        total_sgst += sgst_p
        total_utgst += utgst_p
        total_igst += igst_p
        total_cess += cess_p

        calc_lines.append(
            TaxCalculationLine(
                id=f"TCLL-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                tax_calculation_id=calc_id,
                line_ref=item.line_ref,
                hsn_sac_code=f"{cls_kind}:{classification.code}",
                tax_category=classification.gst_category,
                taxable_base_paise=base_p,
                applied_rate_bps=rate_bps + cess_bps,
                tax_amount_paise=line_tax,
                cgst_paise=cgst_p,
                sgst_paise=sgst_p,
                utgst_paise=utgst_p,
                igst_paise=igst_p,
                cess_paise=cess_p,
            )
        )

    total_tax = total_cgst + total_sgst + total_utgst + total_igst + total_cess
    diff_paise = inv.tax_paise - total_tax
    if abs(diff_paise) > 100:
        findings.append(
            {
                "code": "TAX_VARIANCE",
                "message": (
                    f"Vendor tax {inv.tax_paise} paise differs from calculated {total_tax} paise."
                ),
            }
        )
    if inv.note_type in {"credit_note", "debit_note"}:
        findings.append(
            {
                "code": "NOTE_ADJUSTMENT",
                "message": f"GST calculation applies to {inv.note_type} adjustment.",
            }
        )

    calc = TaxCalculation(
        id=calc_id,
        org_id=org_id,
        invoice_id=inv.id,
        vendor_id=vendor.id,
        tax_domain="gst",
        rule_version_id=rule.id if rule else None,
        regime_code="gst_2017",
        statutory_ref=f"{rule.section_code if rule else 'CGST'} | {cls_kind} {classification.code}",
        effective_date=eff_date,
        pricing_mode=pricing_mode,
        place_of_supply_state=pos_state,
        supplier_state=supplier_state,
        supply_type=supply_type,
        is_reverse_charge=rcm,
        taxable_base_paise=total_base,
        tax_amount_paise=total_tax,
        cgst_paise=total_cgst,
        sgst_paise=total_sgst,
        utgst_paise=total_utgst,
        igst_paise=total_igst,
        cess_paise=total_cess,
        vendor_reported_tax_paise=inv.tax_paise,
        difference_paise=diff_paise,
        explanation=(
            f"{supply_type} supply from state {supplier_state} to PoS {pos_state} "
            f"under {cls_kind} {classification.code} @ {rate_bps / 100:.2f}%"
            + (" (RCM)" if rcm else "")
        ),
        validation_findings_json=findings,
        status="computed",
        created_by_user_id=actor_user_id,
    )
    session.add(calc)
    session.flush()
    for ln in calc_lines:
        session.add(ln)

    # Idempotent RCM liability creation
    if rcm and total_tax > 0:
        idem = f"rcm-{inv.id}"
        existing_liab = session.exec(
            select(TaxLiability).where(
                TaxLiability.org_id == org_id, TaxLiability.idempotency_key == idem
            )
        ).first()
        if existing_liab is None:
            session.add(
                TaxLiability(
                    id=f"TLB-{uuid.uuid4().hex[:10].upper()}",
                    org_id=org_id,
                    tax_calculation_id=calc.id,
                    invoice_id=inv.id,
                    liability_type="rcm_output",
                    amount_paise=total_tax,
                    status="accrued",
                    idempotency_key=idem,
                )
            )

    # Upsert InputTaxCredit record
    itc_status = (
        "blocked_17_5"
        if blocked_17_5
        else "ineligible"
        if supply_type in {"exempt", "nil_rated", "zero_rated", "non_gst"}
        else "potentially_eligible"
    )
    existing_itc = session.exec(
        select(InputTaxCredit).where(
            InputTaxCredit.org_id == org_id, InputTaxCredit.invoice_id == inv.id
        )
    ).first()
    if existing_itc is None:
        session.add(
            InputTaxCredit(
                id=f"ITC-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                tax_calculation_id=calc.id,
                invoice_id=inv.id,
                eligibility_status=itc_status,
                gstr2b_status="unmatched",
                eligible_paise=total_tax if itc_status == "potentially_eligible" else 0,
                ineligible_paise=total_tax if itc_status != "potentially_eligible" else 0,
                reason="Blocked u/s 17(5)" if blocked_17_5 else "",
            )
        )
    else:
        existing_itc.tax_calculation_id = calc.id
        existing_itc.eligibility_status = itc_status
        existing_itc.eligible_paise = total_tax if itc_status == "potentially_eligible" else 0
        existing_itc.ineligible_paise = total_tax if itc_status != "potentially_eligible" else 0
        existing_itc.updated_at = _utc_now()
        session.add(existing_itc)

    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="tax.gst_calculated",
        entity_type="tax_calculation",
        entity_id=calc.id,
        payload={"invoice_id": inv.id, "supply_type": supply_type, "tax_paise": total_tax},
    )
    return calc


def calculate_invoice_tds(
    session: Session,
    *,
    org_id: str,
    invoice_id: str,
    actor_user_id: str,
    category_code: str,
    credit_date: date,
    payment_date: date | None = None,
    deductee_type: str = "company_firm",
    gross_override_paise: int | None = None,
) -> tuple[TaxCalculation, TDSDeduction | None]:
    inv = session.exec(
        select(Invoice).where(Invoice.org_id == org_id, Invoice.id == invoice_id)
    ).first()
    if inv is None:
        raise AppError(404, "INVOICE_NOT_FOUND", "Invoice not found.")

    # Lock vendor row to protect concurrent cumulative FY threshold calculations
    vendor = session.exec(
        select(Vendor).where(Vendor.org_id == org_id, Vendor.id == inv.vendor_id).with_for_update()
    ).first()
    if vendor is None:
        raise AppError(404, "VENDOR_NOT_FOUND", "Vendor not found.")

    if deductee_type == "non_resident":
        calc = TaxCalculation(
            id=f"TCAL-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            invoice_id=inv.id,
            vendor_id=vendor.id,
            tax_domain="tds",
            statutory_ref="UNSUPPORTED_NON_RESIDENT_REVIEW",
            effective_date=credit_date,
            trigger_event_date=min(credit_date, payment_date) if payment_date else credit_date,
            taxable_base_paise=gross_override_paise or inv.subtotal_paise,
            explanation="Non-resident Sec 195 / 393(2) DTAA requires specialist review.",
            validation_findings_json=[
                {"code": "UNSUPPORTED_NON_RESIDENT", "message": "Specialist DTAA review required."}
            ],
            status="unsupported",
            created_by_user_id=actor_user_id,
        )
        session.add(calc)
        session.flush()
        return calc, None

    trigger_date = min(credit_date, payment_date) if payment_date else credit_date
    fy = fiscal_year_for_date(trigger_date)
    gross_paise = gross_override_paise if gross_override_paise is not None else inv.subtotal_paise

    # Idempotency check
    idem_key = f"tds-{inv.id}-{category_code}-{trigger_date.isoformat()}"
    existing_ded = session.exec(
        select(TDSDeduction).where(
            TDSDeduction.org_id == org_id, TDSDeduction.idempotency_key == idem_key
        )
    ).first()
    if existing_ded is not None:
        existing_calc = session.exec(
            select(TaxCalculation).where(
                TaxCalculation.org_id == org_id,
                TaxCalculation.id == existing_ded.tax_calculation_id,
            )
        ).one()
        return existing_calc, existing_ded

    cat = session.exec(
        select(TaxCategory).where(TaxCategory.org_id == org_id, TaxCategory.code == category_code)
    ).first()
    if cat is None:
        raise AppError(422, "UNSUPPORTED_TDS_CATEGORY", f"Unknown TDS category: {category_code}")

    candidates = session.exec(
        select(TaxRuleVersion, TaxRegime)
        .join(TaxRegime, TaxRegime.id == TaxRuleVersion.regime_id)
        .where(
            TaxRuleVersion.org_id == org_id,
            TaxRuleVersion.category_id == cat.id,
            TaxRuleVersion.status == "active",
            TaxRuleVersion.effective_from <= trigger_date,
        )
    ).all()
    matching = [
        (rv, reg)
        for rv, reg in candidates
        if rv.effective_to is None or rv.effective_to >= trigger_date
    ]
    if len(matching) != 1:
        raise AppError(
            422,
            "AMBIGUOUS_OR_MISSING_TDS_RULE",
            f"Expected 1 active TDS rule for {category_code} on {trigger_date}, "
            f"found {len(matching)}.",
        )

    rule, regime = matching[0]
    rates = session.exec(
        select(TaxRate).where(TaxRate.org_id == org_id, TaxRate.rule_version_id == rule.id)
    ).all()
    rate_map = {r.component_code: r.rate_bps for r in rates}

    pan_ok = bool(vendor.pan_masked) or bool(vendor.gstin and validate_gstin(vendor.gstin)[0])
    if not pan_ok:
        applied_bps = rule.higher_rate_no_pan_bps
    elif deductee_type == "individual_huf":
        applied_bps = rate_map.get("TDS_IND_HUF", 0)
    else:
        applied_bps = rate_map.get("TDS_OTHER", 0)

    # Check lower/nil deduction certificate
    cert_used: TaxCertificate | None = None
    certs = session.exec(
        select(TaxCertificate).where(
            TaxCertificate.org_id == org_id,
            TaxCertificate.vendor_id == vendor.id,
            TaxCertificate.status == "active",
            TaxCertificate.valid_from <= trigger_date,
            TaxCertificate.valid_to >= trigger_date,
        )
    ).all()
    for cert in certs:
        if cert.section_code == rule.section_code and (
            cert.limit_paise == 0 or cert.utilized_paise + gross_paise <= cert.limit_paise
        ):
            cert_used = cert
            applied_bps = cert.reduced_rate_bps
            break

    prior_deds = session.exec(
        select(TDSDeduction).where(
            TDSDeduction.org_id == org_id,
            TDSDeduction.vendor_id == vendor.id,
            TDSDeduction.fiscal_year == fy,
            TDSDeduction.section_code == rule.section_code,
        )
    ).all()
    prior_cum = sum(d.gross_amount_paise for d in prior_deds)
    new_cum = prior_cum + gross_paise

    threshold_crossed = (
        (rule.single_txn_threshold_paise > 0 and gross_paise > rule.single_txn_threshold_paise)
        or (rule.annual_threshold_paise > 0 and new_cum > rule.annual_threshold_paise)
        or (rule.single_txn_threshold_paise == 0 and rule.annual_threshold_paise == 0)
    )

    tds_paise = _bps_tax(gross_paise, applied_bps) if threshold_crossed else 0
    if cert_used and tds_paise >= 0:
        cert_used.utilized_paise += gross_paise
        session.add(cert_used)

    calc = TaxCalculation(
        id=f"TCAL-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        invoice_id=inv.id,
        vendor_id=vendor.id,
        tax_domain="tds",
        rule_version_id=rule.id,
        regime_code=regime.code,
        statutory_ref=f"{regime.name} · {rule.section_code} (TRACES {rule.traces_payment_code})",
        effective_date=rule.effective_from,
        trigger_event_date=trigger_date,
        taxable_base_paise=gross_paise,
        tax_amount_paise=tds_paise,
        explanation=(
            f"Trigger {trigger_date} (min of credit {credit_date}, payment {payment_date}) -> "
            f"{regime.code} {rule.section_code}, Form {rule.return_form}, "
            f"cum FY {new_cum} paise, rate {applied_bps / 100:.2f}%"
        ),
        status="computed",
        created_by_user_id=actor_user_id,
    )
    session.add(calc)
    session.flush()

    ded = TDSDeduction(
        id=f"TDS-{uuid.uuid4().hex[:10].upper()}",
        org_id=org_id,
        tax_calculation_id=calc.id,
        vendor_id=vendor.id,
        invoice_id=inv.id,
        rule_version_id=rule.id,
        fiscal_year=fy,
        credit_date=credit_date,
        payment_date=payment_date,
        trigger_event_date=trigger_date,
        regime_code=regime.code,
        section_code=rule.section_code,
        traces_payment_code=rule.traces_payment_code,
        return_form=rule.return_form or "26Q",
        deductee_type=deductee_type,
        pan_available=pan_ok,
        lower_deduction_cert_id=cert_used.id if cert_used else None,
        gross_amount_paise=gross_paise,
        cumulative_fy_paise=new_cum,
        tds_rate_bps=applied_bps,
        tds_amount_paise=tds_paise,
        status="computed",
        idempotency_key=idem_key,
    )
    session.add(ded)

    if tds_paise > 0:
        session.add(
            TaxLiability(
                id=f"TLB-{uuid.uuid4().hex[:10].upper()}",
                org_id=org_id,
                tax_calculation_id=calc.id,
                invoice_id=inv.id,
                liability_type="tds_payable",
                amount_paise=tds_paise,
                status="accrued",
                idempotency_key=f"liab-{idem_key}",
            )
        )

    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="tax.tds_calculated",
        entity_type="tds_deduction",
        entity_id=ded.id,
        payload={
            "regime_code": regime.code,
            "section_code": rule.section_code,
            "tds_paise": tds_paise,
        },
    )
    return calc, ded


def import_gstr2b_csv(
    session: Session,
    *,
    org_id: str,
    actor_user_id: str,
    csv_text: str,
    period_code: str | None = None,
) -> list[TaxReconciliationRecord]:
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    created: list[TaxReconciliationRecord] = []
    per_id: str | None = None
    if period_code:
        per = session.exec(
            select(CompliancePeriod).where(
                CompliancePeriod.org_id == org_id,
                CompliancePeriod.tax_domain == "gst",
                CompliancePeriod.period_code == period_code,
            )
        ).first()
        if per:
            per_id = per.id

    for row in reader:
        sup_gstin = (row.get("supplier_gstin") or "").strip().upper()
        inv_num = (row.get("invoice_number") or "").strip()
        taxable_p = int(row.get("taxable_value_paise") or 0)
        igst_p = int(row.get("igst_paise") or 0)
        cgst_p = int(row.get("cgst_paise") or 0)
        sgst_p = int(row.get("sgst_paise") or 0)
        cess_p = int(row.get("cess_paise") or 0)
        total_2b = igst_p + cgst_p + sgst_p + cess_p

        norm_num = re.sub(r"[^A-Z0-9]", "", inv_num.upper())
        matched_inv = session.exec(
            select(Invoice).where(
                Invoice.org_id == org_id, Invoice.normalized_invoice_number == norm_num
            )
        ).first()

        match_status = "missing_in_books"
        discrepancy = total_2b
        if matched_inv is not None:
            discrepancy = total_2b - matched_inv.tax_paise
            match_status = "matched" if abs(discrepancy) <= 100 else "mismatch"
            itc = session.exec(
                select(InputTaxCredit).where(
                    InputTaxCredit.org_id == org_id,
                    InputTaxCredit.invoice_id == matched_inv.id,
                )
            ).first()
            if itc is not None:
                itc.gstr2b_status = "matched" if match_status == "matched" else "mismatch"
                # Note: GSTR-2B match does NOT override blocked_17_5 or ineligible!
                itc.updated_at = _utc_now()
                session.add(itc)

        rec = TaxReconciliationRecord(
            id=f"TRC-{uuid.uuid4().hex[:10].upper()}",
            org_id=org_id,
            compliance_period_id=per_id,
            source_type="gstr2b_csv",
            supplier_gstin=sup_gstin,
            invoice_number=inv_num,
            taxable_value_paise=taxable_p,
            igst_paise=igst_p,
            cgst_paise=cgst_p,
            sgst_paise=sgst_p,
            cess_paise=cess_p,
            matched_invoice_id=matched_inv.id if matched_inv else None,
            match_status=match_status,
            discrepancy_paise=discrepancy,
            raw_payload_json=dict(row),
        )
        session.add(rec)
        created.append(rec)

    _audit(
        session,
        org_id=org_id,
        actor=actor_user_id,
        event_type="tax.gstr2b_imported",
        entity_type="tax_reconciliation",
        entity_id=org_id,
        payload={"row_count": len(created)},
    )
    return created


def prepare_tax_accounting_mapping(
    *,
    gst_calc: TaxCalculation | None,
    tds_ded: TDSDeduction | None,
    itc: InputTaxCredit | None,
    expense_account_id: str,
    ap_account_id: str,
    input_gst_account_id: str,
    output_gst_account_id: str,
    tds_payable_account_id: str,
) -> list[dict[str, Any]]:
    """Prepare balanced double-entry lines for future ERP-E approved invoice posting."""
    lines: list[dict[str, Any]] = []
    if gst_calc and gst_calc.taxable_base_paise > 0:
        lines.append(
            {
                "account_id": expense_account_id,
                "debit_paise": gst_calc.taxable_base_paise,
                "credit_paise": 0,
                "description": f"Taxable expense ({gst_calc.statutory_ref})",
            }
        )
        if gst_calc.tax_amount_paise > 0:
            is_ineligible = itc is not None and itc.eligibility_status in {
                "ineligible",
                "blocked_17_5",
            }
            tax_debit_acct = expense_account_id if is_ineligible else input_gst_account_id
            lines.append(
                {
                    "account_id": tax_debit_acct,
                    "debit_paise": gst_calc.tax_amount_paise,
                    "credit_paise": 0,
                    "description": "Ineligible GST"
                    if is_ineligible
                    else "Input GST (CGST/SGST/IGST)",
                }
            )
            if gst_calc.is_reverse_charge:
                lines.append(
                    {
                        "account_id": output_gst_account_id,
                        "debit_paise": 0,
                        "credit_paise": gst_calc.tax_amount_paise,
                        "description": "RCM Output GST Liability",
                    }
                )
        gross_ap = gst_calc.taxable_base_paise + (
            0 if gst_calc.is_reverse_charge else gst_calc.tax_amount_paise
        )
        tds_amt = tds_ded.tds_amount_paise if tds_ded else 0
        net_ap = max(0, gross_ap - tds_amt)
        if net_ap > 0:
            lines.append(
                {
                    "account_id": ap_account_id,
                    "debit_paise": 0,
                    "credit_paise": net_ap,
                    "description": "Net Accounts Payable",
                }
            )
        if tds_amt > 0:
            lines.append(
                {
                    "account_id": tds_payable_account_id,
                    "debit_paise": 0,
                    "credit_paise": tds_amt,
                    "description": f"TDS Payable ({tds_ded.section_code if tds_ded else ''})",
                }
            )
    return lines


def ensure_tax_rule_authorized_for_posting(
    session: Session,
    *,
    org_id: str,
    calc: TaxCalculation,
    allow_synthetic_demo: bool = False,
) -> None:
    """Block real financial posting on unsupported calculations or unverified CA rules."""
    if calc.status == "unsupported":
        raise AppError(
            422,
            "UNSUPPORTED_TAX_CALCULATION",
            "Unsupported tax calculation requires specialist review before financial posting.",
        )
    if allow_synthetic_demo:
        require_synthetic_demo_org(org_id)
        return
    if calc.rule_version_id:
        rv = session.exec(
            select(TaxRuleVersion).where(
                TaxRuleVersion.org_id == org_id, TaxRuleVersion.id == calc.rule_version_id
            )
        ).first()
        if rv is not None:
            src = session.exec(
                select(RegulatorySource).where(
                    RegulatorySource.org_id == org_id,
                    RegulatorySource.id == rv.regulatory_source_id,
                )
            ).first()
            if src is not None and src.professional_review_status == "pending_ca_review":
                raise AppError(
                    409,
                    "CA_REVIEW_REQUIRED",
                    "Tax rule is marked pending_ca_review; "
                    "CA verification is required before real financial posting.",
                )
