import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from app.models.entities import (
    GoodsReceiptNote,
    GRNItem,
    Invoice,
    InvoiceItem,
    POItem,
    Policy,
    PurchaseOrder,
)

SEVERITY_PRECEDENCE = {
    "possible_duplicate": 1,
    "tax_discrepancy": 2,
    "missing_grn": 3,
    "extra_charge": 4,
    "rate_variance": 5,
    "deadline_risk": 6,
}

SEVERITY_RANK = {"high": 3, "medium": 2, "low": 1}


@dataclass(frozen=True)
class MatcherFinding:
    finding_type: str
    field: str
    line_ref: str | None
    expected: str
    observed: str
    delta: str
    severity: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class MatchResult:
    primary_type: str
    severity: str
    findings: list[MatcherFinding]
    has_missing_grn: bool
    has_duplicate_candidate: bool
    has_tax_discrepancy: bool
    has_deadline_risk: bool
    variance_bps: int


def normalize_invoice_number(raw: str) -> str:
    """Normalize invoice number for duplicate candidate comparison."""
    return re.sub(r"[^A-Z0-9]", "", raw.upper())


def _safe_bps_delta(expected: int, observed: int) -> int:
    """Calculate basis points delta safely when expected is zero."""
    if expected <= 0:
        return 0 if observed == 0 else 10000
    return round(((observed - expected) / expected) * 10000)


def _format_inr(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    abs_p = abs(paise)
    rupees = abs_p // 100
    rem = abs_p % 100
    s = str(rupees)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        s = ",".join(reversed(groups)) + "," + last3
    return f"{sign}₹{s}.{rem:02d}" if rem else f"{sign}₹{s}"


def match_invoice_three_way(
    *,
    invoice: Invoice,
    invoice_items: list[InvoiceItem],
    po: PurchaseOrder | None,
    po_items: list[POItem],
    grns: list[GoodsReceiptNote],
    grn_items: list[GRNItem],
    sibling_invoices: list[Invoice],
    policy: Policy,
    now: datetime | None = None,
) -> MatchResult:
    """Deterministically compare invoice, PO, GRN, and sibling invoices."""
    findings: list[MatcherFinding] = []
    reference_now = now or datetime.now(UTC)
    if reference_now.tzinfo is None:
        reference_now = reference_now.replace(tzinfo=UTC)

    # 1. Possible duplicate check (normalized invoice number + vendor + PO/total)
    for sibling in sibling_invoices:
        if sibling.id == invoice.id or sibling.vendor_id != invoice.vendor_id:
            continue
        same_norm = sibling.normalized_invoice_number == invoice.normalized_invoice_number
        near_norm = (
            sibling.normalized_invoice_number in invoice.normalized_invoice_number
            or invoice.normalized_invoice_number in sibling.normalized_invoice_number
        )
        same_amount = sibling.total_paise == invoice.total_paise
        same_po = po is not None and sibling.po_id == po.id
        if (same_norm or near_norm) and (same_amount or same_po):
            findings.append(
                MatcherFinding(
                    finding_type="possible_duplicate",
                    field="invoice_number",
                    line_ref=None,
                    expected=f"Unique invoice (matches {sibling.invoice_number})",
                    observed=invoice.invoice_number,
                    delta="Duplicate candidate",
                    severity="high",
                    message=(
                        f"Invoice {invoice.invoice_number} resembles {sibling.invoice_number} "
                        f"for the same vendor and amount/PO; verify before rejection."
                    ),
                )
            )
            break

    # 2. Missing PO check (zero-denominator / no-PO edge case)
    if po is None:
        findings.append(
            MatcherFinding(
                finding_type="missing_grn" if policy.require_grn else "extra_charge",
                field="po_id",
                line_ref=None,
                expected="Valid Purchase Order",
                observed="No PO linked",
                delta="Unmatched",
                severity="high",
                message="Invoice has no linked Purchase Order.",
            )
        )

    po_by_ref = {item.line_ref: item for item in po_items}

    # Aggregate GRN received quantities by line_ref
    received_by_ref: dict[str, int] = {}
    for item in grn_items:
        received_by_ref[item.line_ref] = received_by_ref.get(item.line_ref, 0) + item.received_qty

    has_grn_record = len(grns) > 0

    # 3. Line-level checks (GRN quantity, unit rate variance, extra charges, line tax)
    max_abs_bps = 0
    for inv_line in invoice_items:
        po_line = po_by_ref.get(inv_line.line_ref)

        # Missing GRN / short receipt
        received_qty = received_by_ref.get(inv_line.line_ref, 0)
        if not has_grn_record or received_qty < inv_line.qty:
            findings.append(
                MatcherFinding(
                    finding_type="missing_grn",
                    field="received_qty",
                    line_ref=inv_line.line_ref,
                    expected=str(inv_line.qty),
                    observed=str(received_qty) if has_grn_record else "No GRN",
                    delta=f"-{inv_line.qty - received_qty}" if has_grn_record else "Missing GRN",
                    severity="high" if policy.require_grn else "medium",
                    message=(
                        f"Line {inv_line.line_ref}: invoiced qty {inv_line.qty} exceeds "
                        f"recorded GRN receipt ({received_qty})."
                    ),
                )
            )

        # Rate variance
        if po_line is not None:
            bps = _safe_bps_delta(po_line.unit_price_paise, inv_line.unit_price_paise)
            max_abs_bps = max(max_abs_bps, abs(bps))
            if inv_line.unit_price_paise != po_line.unit_price_paise:
                pct = bps / 100.0
                sev = "high" if abs(bps) > policy.rate_tolerance_bps * 2 else "medium"
                if abs(bps) <= policy.rate_tolerance_bps:
                    sev = "low"
                findings.append(
                    MatcherFinding(
                        finding_type="rate_variance",
                        field="unit_price_paise",
                        line_ref=inv_line.line_ref,
                        expected=_format_inr(po_line.unit_price_paise),
                        observed=_format_inr(inv_line.unit_price_paise),
                        delta=f"{pct:+.2f}%",
                        severity=sev,
                        message=(
                            f"Line {inv_line.line_ref}: unit price differs by {pct:+.2f}% "
                            f"(policy tolerance {policy.rate_tolerance_bps / 100:.2f}%)."
                        ),
                    )
                )

        # Extra charges (e.g., unplanned freight/packing)
        if inv_line.extra_charge_paise > 0:
            sev = (
                "high"
                if inv_line.extra_charge_paise > policy.extra_charge_limit_paise
                else "medium"
            )
            findings.append(
                MatcherFinding(
                    finding_type="extra_charge",
                    field="extra_charge_paise",
                    line_ref=inv_line.line_ref,
                    expected=_format_inr(0),
                    observed=_format_inr(inv_line.extra_charge_paise),
                    delta=f"+{_format_inr(inv_line.extra_charge_paise)}",
                    severity=sev,
                    message=(
                        f"Line {inv_line.line_ref}: unplanned extra charge of "
                        f"{_format_inr(inv_line.extra_charge_paise)}."
                    ),
                )
            )

    # 4. Tax discrepancy check (sum of line taxes vs header tax or subtotal/total mismatch)
    line_tax_sum = sum(item.tax_paise for item in invoice_items)
    expected_total = invoice.subtotal_paise + invoice.tax_paise
    if line_tax_sum != invoice.tax_paise or expected_total != invoice.total_paise:
        findings.append(
            MatcherFinding(
                finding_type="tax_discrepancy",
                field="tax_paise",
                line_ref=None,
                expected=f"Tax {_format_inr(line_tax_sum)} / Total {_format_inr(expected_total)}",
                observed=(
                    f"Tax {_format_inr(invoice.tax_paise)} / "
                    f"Total {_format_inr(invoice.total_paise)}"
                ),
                delta=_format_inr(invoice.tax_paise - line_tax_sum),
                severity="high",
                message="Invoice tax total does not reconcile with line taxes or grand total.",
            )
        )

    # 5. Deadline risk check
    due_dt = invoice.due_date
    if due_dt.tzinfo is None:
        due_dt = due_dt.replace(tzinfo=UTC)
    days_remaining = (due_dt - reference_now).days
    if days_remaining <= policy.deadline_warning_days:
        findings.append(
            MatcherFinding(
                finding_type="deadline_risk",
                field="due_date",
                line_ref=None,
                expected=f"> {policy.deadline_warning_days} days buffer",
                observed=f"{days_remaining} days remaining",
                delta=f"{days_remaining}d",
                severity="high" if days_remaining <= 1 else "medium",
                message=(
                    f"Configured payment deadline approaching ({days_remaining} days left); "
                    "prioritize review."
                ),
            )
        )

    if not findings:
        return MatchResult(
            primary_type="matched",
            severity="low",
            findings=[],
            has_missing_grn=False,
            has_duplicate_candidate=False,
            has_tax_discrepancy=False,
            has_deadline_risk=False,
            variance_bps=0,
        )

    # Select primary_type by documented precedence, then highest severity
    ordered = sorted(
        findings,
        key=lambda f: (
            SEVERITY_PRECEDENCE.get(f.finding_type, 99),
            -SEVERITY_RANK.get(f.severity, 0),
        ),
    )
    highest_sev = max(findings, key=lambda f: SEVERITY_RANK.get(f.severity, 0)).severity

    return MatchResult(
        primary_type=ordered[0].finding_type,
        severity=highest_sev,
        findings=findings,
        has_missing_grn=any(f.finding_type == "missing_grn" for f in findings),
        has_duplicate_candidate=any(f.finding_type == "possible_duplicate" for f in findings),
        has_tax_discrepancy=any(f.finding_type == "tax_discrepancy" for f in findings),
        has_deadline_risk=any(f.finding_type == "deadline_risk" for f in findings),
        variance_bps=max_abs_bps,
    )
