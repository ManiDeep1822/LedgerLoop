from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.core.auth import (
    WRITE_ROLES,
    AuthContext,
    get_current_auth,
    get_tenant_session,
    require_csrf,
    require_roles,
)
from app.core.errors import AppError
from app.core.tenant import set_tenant_context
from app.models.entities import (
    HSNClassification,
    InputTaxCredit,
    Invoice,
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
from app.services.tax import (
    calculate_invoice_gst,
    calculate_invoice_tds,
    create_draft_tax_rule,
    create_org_tax_registration,
    import_gstr2b_csv,
    seed_default_indian_tax_rules,
    transition_tax_rule,
)

router = APIRouter(tags=["tax"])

TAX_ADMIN_ROLES = ("CONTROLLER", "FINANCE_ADMIN")


class RegistrationCreateIn(BaseModel):
    location_name: str = Field(min_length=1, max_length=120)
    gstin: str = Field(min_length=15, max_length=15)
    pan_masked: str = ""
    tan: str = ""
    is_primary: bool = False
    composition_scheme: bool = False


class TaxRateIn(BaseModel):
    component_code: str
    rate_bps: int = Field(ge=0)
    cess_bps: int = Field(default=0, ge=0)


class TaxRuleCreateIn(BaseModel):
    regime_id: str
    category_id: str
    regulatory_source_id: str
    section_code: str = Field(min_length=1, max_length=64)
    effective_from: date
    effective_to: date | None = None
    description: str = Field(min_length=1, max_length=300)
    traces_payment_code: str | None = None
    return_form: str | None = None
    is_rcm: bool = False
    is_itc_blocked_17_5: bool = False
    single_txn_threshold_paise: int = Field(default=0, ge=0)
    annual_threshold_paise: int = Field(default=0, ge=0)
    higher_rate_no_pan_bps: int = Field(default=2000, ge=0)
    rates: list[TaxRateIn] = Field(default_factory=list)


class GstComputeIn(BaseModel):
    hsn_sac_code: str | None = None
    place_of_supply_state: str | None = None
    pricing_mode: str = "exclusive"
    is_reverse_charge: bool | None = None
    is_itc_blocked_17_5: bool | None = None
    line_discounts_paise: dict[str, int] | None = None


class TdsComputeIn(BaseModel):
    category_code: str
    credit_date: date
    payment_date: date | None = None
    deductee_type: str = "company_firm"
    gross_override_paise: int | None = Field(default=None, ge=0)


class ItcUpdateIn(BaseModel):
    eligibility_status: str
    reversed_paise: int | None = Field(default=None, ge=0)
    reclaimed_paise: int | None = Field(default=None, ge=0)
    reason: str = ""


class Gstr2bImportIn(BaseModel):
    csv_text: str = Field(min_length=1)
    period_code: str | None = None


class CertificateCreateIn(BaseModel):
    vendor_id: str
    certificate_number: str = Field(min_length=3, max_length=64)
    section_code: str
    reduced_rate_bps: int = Field(ge=0)
    valid_from: date
    valid_to: date
    limit_paise: int = Field(default=0, ge=0)


def _serialize_calc(session: Session, c: TaxCalculation) -> dict[str, Any]:
    lines = list(
        session.exec(
            select(TaxCalculationLine).where(
                TaxCalculationLine.org_id == c.org_id,
                TaxCalculationLine.tax_calculation_id == c.id,
            )
        ).all()
    )
    return {
        "id": c.id,
        "org_id": c.org_id,
        "invoice_id": c.invoice_id,
        "vendor_id": c.vendor_id,
        "tax_domain": c.tax_domain,
        "rule_version_id": c.rule_version_id,
        "regime_code": c.regime_code,
        "statutory_ref": c.statutory_ref,
        "effective_date": c.effective_date.isoformat(),
        "trigger_event_date": c.trigger_event_date.isoformat() if c.trigger_event_date else None,
        "pricing_mode": c.pricing_mode,
        "place_of_supply_state": c.place_of_supply_state,
        "supplier_state": c.supplier_state,
        "supply_type": c.supply_type,
        "is_reverse_charge": c.is_reverse_charge,
        "taxable_base_paise": c.taxable_base_paise,
        "tax_amount_paise": c.tax_amount_paise,
        "cgst_paise": c.cgst_paise,
        "sgst_paise": c.sgst_paise,
        "utgst_paise": c.utgst_paise,
        "igst_paise": c.igst_paise,
        "cess_paise": c.cess_paise,
        "vendor_reported_tax_paise": c.vendor_reported_tax_paise,
        "difference_paise": c.difference_paise,
        "rounding_note": c.rounding_note,
        "explanation": c.explanation,
        "validation_findings": c.validation_findings_json,
        "professional_review_status": c.professional_review_status,
        "status": c.status,
        "created_at": c.created_at.isoformat(),
        "lines": [
            {
                "id": ln.id,
                "line_ref": ln.line_ref,
                "hsn_sac_code": ln.hsn_sac_code,
                "tax_category": ln.tax_category,
                "taxable_base_paise": ln.taxable_base_paise,
                "applied_rate_bps": ln.applied_rate_bps,
                "tax_amount_paise": ln.tax_amount_paise,
                "cgst_paise": ln.cgst_paise,
                "sgst_paise": ln.sgst_paise,
                "utgst_paise": ln.utgst_paise,
                "igst_paise": ln.igst_paise,
                "cess_paise": ln.cess_paise,
            }
            for ln in lines
        ],
    }


@router.get("/tax/overview")
def tax_overview(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    rules = session.exec(
        select(TaxRuleVersion).where(
            TaxRuleVersion.org_id == auth.org_id, TaxRuleVersion.status == "active"
        )
    ).all()
    regs = session.exec(
        select(OrgTaxRegistration).where(
            OrgTaxRegistration.org_id == auth.org_id,
            OrgTaxRegistration.active == True,  # noqa: E712
        )
    ).all()
    itcs = session.exec(select(InputTaxCredit).where(InputTaxCredit.org_id == auth.org_id)).all()
    tds_deds = session.exec(select(TDSDeduction).where(TDSDeduction.org_id == auth.org_id)).all()
    liabs = session.exec(select(TaxLiability).where(TaxLiability.org_id == auth.org_id)).all()
    return {
        "active_rule_count": len(rules),
        "registration_count": len(regs),
        "total_eligible_itc_paise": sum(i.eligible_paise for i in itcs),
        "total_ineligible_itc_paise": sum(i.ineligible_paise for i in itcs),
        "total_tds_deducted_paise": sum(d.tds_amount_paise for d in tds_deds),
        "total_rcm_liability_paise": sum(
            lb.amount_paise for lb in liabs if lb.liability_type == "rcm_output"
        ),
        "ca_validation_required": True,
    }


@router.get("/tax/registrations")
def list_registrations(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    rows = session.exec(
        select(OrgTaxRegistration).where(OrgTaxRegistration.org_id == auth.org_id)
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "location_name": r.location_name,
                "gstin": r.gstin,
                "state_code": r.state_code,
                "is_union_territory": r.is_union_territory,
                "is_primary": r.is_primary,
                "pan_masked": r.pan_masked,
                "tan": r.tan,
                "composition_scheme": r.composition_scheme,
                "active": r.active,
            }
            for r in rows
        ]
    }


@router.post("/tax/registrations")
def create_registration_route(
    body: RegistrationCreateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*TAX_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    reg = create_org_tax_registration(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        location_name=body.location_name,
        gstin=body.gstin,
        pan_masked=body.pan_masked,
        tan=body.tan,
        is_primary=body.is_primary,
        composition_scheme=body.composition_scheme,
    )
    rid = reg.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(OrgTaxRegistration).where(
            OrgTaxRegistration.org_id == auth.org_id, OrgTaxRegistration.id == rid
        )
    ).one()
    return {
        "id": fresh.id,
        "location_name": fresh.location_name,
        "gstin": fresh.gstin,
        "state_code": fresh.state_code,
        "is_union_territory": fresh.is_union_territory,
        "is_primary": fresh.is_primary,
    }


@router.get("/tax/rules")
def list_tax_rules(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    status: str | None = None,
) -> dict[str, Any]:
    stmt = (
        select(TaxRuleVersion, TaxRegime, TaxCategory)
        .join(TaxRegime, TaxRegime.id == TaxRuleVersion.regime_id)
        .join(TaxCategory, TaxCategory.id == TaxRuleVersion.category_id)
        .where(TaxRuleVersion.org_id == auth.org_id)
        .order_by(TaxRuleVersion.effective_from.desc(), TaxRuleVersion.section_code)
    )
    if status:
        stmt = stmt.where(TaxRuleVersion.status == status)
    rows = session.exec(stmt).all()
    regimes = session.exec(select(TaxRegime).where(TaxRegime.org_id == auth.org_id)).all()
    categories = session.exec(select(TaxCategory).where(TaxCategory.org_id == auth.org_id)).all()
    sources = session.exec(
        select(RegulatorySource).where(RegulatorySource.org_id == auth.org_id)
    ).all()
    return {
        "items": [
            {
                "id": rv.id,
                "version_number": rv.version_number,
                "regime_id": reg.id,
                "regime_code": reg.code,
                "regime_name": reg.name,
                "tax_domain": reg.tax_domain,
                "category_id": cat.id,
                "category_code": cat.code,
                "section_code": rv.section_code,
                "traces_payment_code": rv.traces_payment_code,
                "return_form": rv.return_form,
                "description": rv.description,
                "effective_from": rv.effective_from.isoformat(),
                "effective_to": rv.effective_to.isoformat() if rv.effective_to else None,
                "status": rv.status,
                "is_rcm": rv.is_rcm,
                "is_itc_blocked_17_5": rv.is_itc_blocked_17_5,
                "single_txn_threshold_paise": rv.single_txn_threshold_paise,
                "annual_threshold_paise": rv.annual_threshold_paise,
                "higher_rate_no_pan_bps": rv.higher_rate_no_pan_bps,
            }
            for rv, reg, cat in rows
        ],
        "regimes": [{"id": r.id, "code": r.code, "name": r.name} for r in regimes],
        "categories": [
            {"id": c.id, "code": c.code, "name": c.name, "tax_domain": c.tax_domain}
            for c in categories
        ],
        "sources": [
            {
                "id": s.id,
                "source_url": s.source_url,
                "legislation_ref": s.legislation_ref,
                "effective_date": s.effective_date.isoformat(),
                "professional_review_status": s.professional_review_status,
            }
            for s in sources
        ],
    }


@router.get("/tax/rules/{rule_id}")
def get_tax_rule_detail(
    rule_id: str,
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    rv = session.exec(
        select(TaxRuleVersion).where(
            TaxRuleVersion.org_id == auth.org_id, TaxRuleVersion.id == rule_id
        )
    ).first()
    if rv is None:
        raise AppError(404, "TAX_RULE_NOT_FOUND", "Tax rule version not found.")
    rates = session.exec(
        select(TaxRate).where(TaxRate.org_id == auth.org_id, TaxRate.rule_version_id == rv.id)
    ).all()
    src = session.exec(
        select(RegulatorySource).where(
            RegulatorySource.org_id == auth.org_id,
            RegulatorySource.id == rv.regulatory_source_id,
        )
    ).first()
    return {
        "id": rv.id,
        "version_number": rv.version_number,
        "section_code": rv.section_code,
        "traces_payment_code": rv.traces_payment_code,
        "return_form": rv.return_form,
        "description": rv.description,
        "effective_from": rv.effective_from.isoformat(),
        "effective_to": rv.effective_to.isoformat() if rv.effective_to else None,
        "status": rv.status,
        "is_rcm": rv.is_rcm,
        "is_itc_blocked_17_5": rv.is_itc_blocked_17_5,
        "single_txn_threshold_paise": rv.single_txn_threshold_paise,
        "annual_threshold_paise": rv.annual_threshold_paise,
        "higher_rate_no_pan_bps": rv.higher_rate_no_pan_bps,
        "rates": [
            {"id": rt.id, "component_code": rt.component_code, "rate_bps": rt.rate_bps}
            for rt in rates
        ],
        "regulatory_source": {
            "source_url": src.source_url,
            "legislation_ref": src.legislation_ref,
            "professional_review_status": src.professional_review_status,
        }
        if src
        else None,
    }


@router.post("/tax/rules/bootstrap")
def bootstrap_tax_rules_route(
    auth: Annotated[AuthContext, Depends(require_roles(*TAX_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, int]:
    res = seed_default_indian_tax_rules(session, auth.org_id, auth.user_id)
    session.commit()
    return res


@router.post("/tax/rules")
def create_tax_rule_route(
    body: TaxRuleCreateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*TAX_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    rv = create_draft_tax_rule(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        regime_id=body.regime_id,
        category_id=body.category_id,
        regulatory_source_id=body.regulatory_source_id,
        section_code=body.section_code,
        effective_from=body.effective_from,
        effective_to=body.effective_to,
        description=body.description,
        traces_payment_code=body.traces_payment_code,
        return_form=body.return_form,
        is_rcm=body.is_rcm,
        is_itc_blocked_17_5=body.is_itc_blocked_17_5,
        single_txn_threshold_paise=body.single_txn_threshold_paise,
        annual_threshold_paise=body.annual_threshold_paise,
        higher_rate_no_pan_bps=body.higher_rate_no_pan_bps,
        rates=[r.model_dump() for r in body.rates],
    )
    rid = rv.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(TaxRuleVersion).where(TaxRuleVersion.org_id == auth.org_id, TaxRuleVersion.id == rid)
    ).one()
    return {"id": fresh.id, "status": fresh.status, "section_code": fresh.section_code}


@router.post("/tax/rules/{rule_id}/{action}")
def transition_tax_rule_route(
    rule_id: str,
    action: str,
    auth: Annotated[AuthContext, Depends(require_roles(*TAX_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    rv = transition_tax_rule(
        session,
        org_id=auth.org_id,
        rule_id=rule_id,
        actor_user_id=auth.user_id,
        action=action,
    )
    rid = rv.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(TaxRuleVersion).where(TaxRuleVersion.org_id == auth.org_id, TaxRuleVersion.id == rid)
    ).one()
    return {"id": fresh.id, "status": fresh.status}


@router.get("/tax/hsn-sac")
def list_hsn_sac(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    hsns = session.exec(
        select(HSNClassification).where(HSNClassification.org_id == auth.org_id)
    ).all()
    sacs = session.exec(
        select(SACClassification).where(SACClassification.org_id == auth.org_id)
    ).all()
    return {
        "hsn": [
            {
                "id": h.id,
                "code": h.code,
                "description": h.description,
                "gst_category": h.gst_category,
                "gst_rate_bps": h.gst_rate_bps,
                "cess_bps": h.cess_bps,
                "is_rcm_applicable": h.is_rcm_applicable,
                "is_itc_blocked_17_5": h.is_itc_blocked_17_5,
            }
            for h in hsns
        ],
        "sac": [
            {
                "id": s.id,
                "code": s.code,
                "description": s.description,
                "gst_category": s.gst_category,
                "gst_rate_bps": s.gst_rate_bps,
                "cess_bps": s.cess_bps,
                "is_rcm_applicable": s.is_rcm_applicable,
                "is_itc_blocked_17_5": s.is_itc_blocked_17_5,
            }
            for s in sacs
        ],
    }


@router.post("/tax/certificates")
def create_certificate_route(
    body: CertificateCreateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*TAX_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    cert = TaxCertificate(
        id=f"TCRT-{uuid.uuid4().hex[:10].upper()}",
        org_id=auth.org_id,
        vendor_id=body.vendor_id,
        certificate_number=body.certificate_number.strip().upper(),
        section_code=body.section_code.strip(),
        reduced_rate_bps=body.reduced_rate_bps,
        valid_from=body.valid_from,
        valid_to=body.valid_to,
        limit_paise=body.limit_paise,
    )
    session.add(cert)
    cid = cert.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(TaxCertificate).where(TaxCertificate.org_id == auth.org_id, TaxCertificate.id == cid)
    ).one()
    return {
        "id": fresh.id,
        "certificate_number": fresh.certificate_number,
        "reduced_rate_bps": fresh.reduced_rate_bps,
    }


@router.get("/tax/calculations")
def list_calculations(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    tax_domain: str | None = None,
    invoice_id: str | None = None,
) -> dict[str, Any]:
    stmt = (
        select(TaxCalculation)
        .where(TaxCalculation.org_id == auth.org_id)
        .order_by(TaxCalculation.created_at.desc())
    )
    if tax_domain:
        stmt = stmt.where(TaxCalculation.tax_domain == tax_domain)
    if invoice_id:
        stmt = stmt.where(TaxCalculation.invoice_id == invoice_id)
    rows = session.exec(stmt).all()
    return {"items": [_serialize_calc(session, c) for c in rows]}


@router.post("/tax/invoices/{invoice_id}/compute-gst")
def compute_invoice_gst_route(
    invoice_id: str,
    body: GstComputeIn,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    calc = calculate_invoice_gst(
        session,
        org_id=auth.org_id,
        invoice_id=invoice_id,
        actor_user_id=auth.user_id,
        hsn_sac_code=body.hsn_sac_code,
        place_of_supply_state=body.place_of_supply_state,
        pricing_mode=body.pricing_mode,
        is_reverse_charge=body.is_reverse_charge,
        is_itc_blocked_17_5=body.is_itc_blocked_17_5,
        line_discounts_paise=body.line_discounts_paise,
    )
    cid = calc.id
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(TaxCalculation).where(TaxCalculation.org_id == auth.org_id, TaxCalculation.id == cid)
    ).one()
    return _serialize_calc(session, fresh)


@router.post("/tax/invoices/{invoice_id}/compute-tds")
def compute_invoice_tds_route(
    invoice_id: str,
    body: TdsComputeIn,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    calc, ded = calculate_invoice_tds(
        session,
        org_id=auth.org_id,
        invoice_id=invoice_id,
        actor_user_id=auth.user_id,
        category_code=body.category_code,
        credit_date=body.credit_date,
        payment_date=body.payment_date,
        deductee_type=body.deductee_type,
        gross_override_paise=body.gross_override_paise,
    )
    cid = calc.id
    did = ded.id if ded else None
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh_c = session.exec(
        select(TaxCalculation).where(TaxCalculation.org_id == auth.org_id, TaxCalculation.id == cid)
    ).one()
    fresh_d = (
        session.exec(
            select(TDSDeduction).where(TDSDeduction.org_id == auth.org_id, TDSDeduction.id == did)
        ).first()
        if did
        else None
    )
    return {
        "calculation": _serialize_calc(session, fresh_c),
        "deduction": {
            "id": fresh_d.id,
            "fiscal_year": fresh_d.fiscal_year,
            "trigger_event_date": fresh_d.trigger_event_date.isoformat(),
            "regime_code": fresh_d.regime_code,
            "section_code": fresh_d.section_code,
            "traces_payment_code": fresh_d.traces_payment_code,
            "return_form": fresh_d.return_form,
            "gross_amount_paise": fresh_d.gross_amount_paise,
            "cumulative_fy_paise": fresh_d.cumulative_fy_paise,
            "tds_rate_bps": fresh_d.tds_rate_bps,
            "tds_amount_paise": fresh_d.tds_amount_paise,
        }
        if fresh_d
        else None,
    }


@router.get("/tax/itc")
def list_itc(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    eligibility_status: str | None = None,
) -> dict[str, Any]:
    stmt = (
        select(InputTaxCredit, Invoice, Vendor)
        .join(
            Invoice,
            (Invoice.id == InputTaxCredit.invoice_id) & (Invoice.org_id == InputTaxCredit.org_id),
        )
        .join(Vendor, (Vendor.id == Invoice.vendor_id) & (Vendor.org_id == Invoice.org_id))
        .where(InputTaxCredit.org_id == auth.org_id)
    )
    if eligibility_status:
        stmt = stmt.where(InputTaxCredit.eligibility_status == eligibility_status)
    rows = session.exec(stmt).all()
    return {
        "items": [
            {
                "id": itc.id,
                "invoice_id": inv.id,
                "invoice_number": inv.invoice_number,
                "vendor_name": v.name,
                "eligibility_status": itc.eligibility_status,
                "gstr2b_status": itc.gstr2b_status,
                "eligible_paise": itc.eligible_paise,
                "ineligible_paise": itc.ineligible_paise,
                "reversed_paise": itc.reversed_paise,
                "reclaimed_paise": itc.reclaimed_paise,
                "reason": itc.reason,
            }
            for itc, inv, v in rows
        ]
    }


@router.patch("/tax/itc/{itc_id}")
def update_itc_route(
    itc_id: str,
    body: ItcUpdateIn,
    auth: Annotated[AuthContext, Depends(require_roles(*WRITE_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    valid_statuses = {
        "potentially_eligible",
        "pending_docs",
        "eligible",
        "ineligible",
        "blocked_17_5",
        "reversed",
        "reclaimed",
    }
    if body.eligibility_status not in valid_statuses:
        raise AppError(422, "INVALID_ITC_STATUS", "Invalid ITC eligibility status.")
    itc = session.exec(
        select(InputTaxCredit).where(
            InputTaxCredit.org_id == auth.org_id, InputTaxCredit.id == itc_id
        )
    ).first()
    if itc is None:
        raise AppError(404, "ITC_NOT_FOUND", "Input tax credit record not found.")
    itc.eligibility_status = body.eligibility_status
    if body.reversed_paise is not None:
        itc.reversed_paise = body.reversed_paise
    if body.reclaimed_paise is not None:
        itc.reclaimed_paise = body.reclaimed_paise
    if body.reason:
        itc.reason = body.reason
    itc.updated_at = datetime.now(UTC)
    session.add(itc)
    session.commit()
    set_tenant_context(session, auth.org_id)
    fresh = session.exec(
        select(InputTaxCredit).where(
            InputTaxCredit.org_id == auth.org_id, InputTaxCredit.id == itc_id
        )
    ).one()
    return {
        "id": fresh.id,
        "eligibility_status": fresh.eligibility_status,
        "reversed_paise": fresh.reversed_paise,
        "reclaimed_paise": fresh.reclaimed_paise,
    }


@router.get("/tax/reconciliation")
def list_reconciliation(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    rows = session.exec(
        select(TaxReconciliationRecord)
        .where(TaxReconciliationRecord.org_id == auth.org_id)
        .order_by(TaxReconciliationRecord.imported_at.desc())
    ).all()
    return {
        "items": [
            {
                "id": r.id,
                "source_type": r.source_type,
                "supplier_gstin": r.supplier_gstin,
                "invoice_number": r.invoice_number,
                "taxable_value_paise": r.taxable_value_paise,
                "total_gst_paise": r.igst_paise + r.cgst_paise + r.sgst_paise + r.cess_paise,
                "matched_invoice_id": r.matched_invoice_id,
                "match_status": r.match_status,
                "discrepancy_paise": r.discrepancy_paise,
            }
            for r in rows
        ]
    }


@router.post("/tax/reconciliation/gstr2b-import")
def import_gstr2b_route(
    body: Gstr2bImportIn,
    auth: Annotated[AuthContext, Depends(require_roles(*TAX_ADMIN_ROLES))],
    session: Annotated[Session, Depends(get_tenant_session)],
    _csrf: Annotated[None, Depends(require_csrf)],
) -> dict[str, Any]:
    recs = import_gstr2b_csv(
        session,
        org_id=auth.org_id,
        actor_user_id=auth.user_id,
        csv_text=body.csv_text,
        period_code=body.period_code,
    )
    count = len(recs)
    session.commit()
    return {"imported_count": count}


@router.get("/reports/gst")
def gst_report(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> dict[str, Any]:
    calcs = session.exec(
        select(TaxCalculation, Invoice, Vendor)
        .join(
            Invoice,
            (Invoice.id == TaxCalculation.invoice_id) & (Invoice.org_id == TaxCalculation.org_id),
        )
        .join(
            Vendor,
            (Vendor.id == TaxCalculation.vendor_id) & (Vendor.org_id == TaxCalculation.org_id),
        )
        .where(TaxCalculation.org_id == auth.org_id, TaxCalculation.tax_domain == "gst")
        .order_by(TaxCalculation.created_at.desc())
    ).all()
    return {
        "disclaimer": (
            "Internal compliance register only; qualified CA validation required "
            "before statutory GSTR-3B filing."
        ),
        "items": [
            {
                "id": c.id,
                "invoice_number": inv.invoice_number,
                "vendor_name": v.name,
                "vendor_gstin": v.gstin,
                "supply_type": c.supply_type,
                "is_reverse_charge": c.is_reverse_charge,
                "taxable_base_paise": c.taxable_base_paise,
                "cgst_paise": c.cgst_paise,
                "sgst_paise": c.sgst_paise,
                "utgst_paise": c.utgst_paise,
                "igst_paise": c.igst_paise,
                "cess_paise": c.cess_paise,
                "total_gst_paise": c.tax_amount_paise,
                "status": c.status,
            }
            for c, inv, v in calcs
        ],
    }


@router.get("/reports/gst/export.csv")
def gst_report_csv(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
) -> Response:
    data = gst_report(auth=auth, session=session)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "Invoice",
            "Vendor",
            "GSTIN",
            "Supply Type",
            "RCM",
            "Taxable (INR)",
            "CGST",
            "SGST",
            "UTGST",
            "IGST",
            "Total GST",
        ]
    )
    for r in data["items"]:
        w.writerow(
            [
                r["invoice_number"],
                r["vendor_name"],
                r["vendor_gstin"],
                r["supply_type"],
                r["is_reverse_charge"],
                f"{r['taxable_base_paise'] / 100:.2f}",
                f"{r['cgst_paise'] / 100:.2f}",
                f"{r['sgst_paise'] / 100:.2f}",
                f"{r['utgst_paise'] / 100:.2f}",
                f"{r['igst_paise'] / 100:.2f}",
                f"{r['total_gst_paise'] / 100:.2f}",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="gst-purchase-register.csv"'},
    )


@router.get("/reports/tds")
def tds_report(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    fiscal_year: str | None = Query(default=None),
) -> dict[str, Any]:
    stmt = (
        select(TDSDeduction, Invoice, Vendor)
        .join(
            Invoice,
            (Invoice.id == TDSDeduction.invoice_id) & (Invoice.org_id == TDSDeduction.org_id),
        )
        .join(
            Vendor, (Vendor.id == TDSDeduction.vendor_id) & (Vendor.org_id == TDSDeduction.org_id)
        )
        .where(TDSDeduction.org_id == auth.org_id)
        .order_by(TDSDeduction.trigger_event_date.desc())
    )
    if fiscal_year:
        stmt = stmt.where(TDSDeduction.fiscal_year == fiscal_year)
    rows = session.exec(stmt).all()
    return {
        "disclaimer": (
            "Internal TDS register only; verify Form 140/144/26Q and TRACES codes "
            "with a qualified CA before filing."
        ),
        "items": [
            {
                "id": d.id,
                "invoice_number": inv.invoice_number,
                "vendor_name": v.name,
                "fiscal_year": d.fiscal_year,
                "trigger_event_date": d.trigger_event_date.isoformat(),
                "regime_code": d.regime_code,
                "section_code": d.section_code,
                "traces_payment_code": d.traces_payment_code,
                "return_form": d.return_form,
                "gross_amount_paise": d.gross_amount_paise,
                "cumulative_fy_paise": d.cumulative_fy_paise,
                "tds_rate_bps": d.tds_rate_bps,
                "tds_amount_paise": d.tds_amount_paise,
                "pan_available": d.pan_available,
            }
            for d, inv, v in rows
        ],
    }


@router.get("/reports/tds/export.csv")
def tds_report_csv(
    auth: Annotated[AuthContext, Depends(get_current_auth)],
    session: Annotated[Session, Depends(get_tenant_session)],
    fiscal_year: str | None = Query(default=None),
) -> Response:
    data = tds_report(auth=auth, session=session, fiscal_year=fiscal_year)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "Invoice",
            "Vendor",
            "FY",
            "Trigger Date",
            "Regime",
            "Section",
            "TRACES",
            "Form",
            "Gross (INR)",
            "TDS (INR)",
        ]
    )
    for r in data["items"]:
        w.writerow(
            [
                r["invoice_number"],
                r["vendor_name"],
                r["fiscal_year"],
                r["trigger_event_date"],
                r["regime_code"],
                r["section_code"],
                r["traces_payment_code"],
                r["return_form"],
                f"{r['gross_amount_paise'] / 100:.2f}",
                f"{r['tds_amount_paise'] / 100:.2f}",
            ]
        )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="tds-deduction-register.csv"'},
    )
