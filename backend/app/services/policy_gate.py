from dataclasses import dataclass

from app.models.entities import Invoice, Policy, Reviewer, Vendor
from app.services.matcher import MatchResult

ALLOWED_ACTIONS = frozenset(
    {
        "recommend_approve",
        "hold",
        "request_information",
        "reject_duplicate",
        "prioritise_payment_review",
        "escalate",
    }
)


@dataclass(frozen=True)
class RetrievedEvidenceItem:
    memory_id: str
    source_case_id: str
    vendor_id: str
    exception_type: str
    decision_action: str
    reason: str
    date: str
    policy_version: str
    verified_outcome: str | None
    applicable: bool
    conflict: bool = False
    superseded: bool = False


@dataclass(frozen=True)
class PolicyGateResult:
    final_action: str
    evidence_status: str
    safety_flags: list[str]
    gate_overridden: bool
    requires_human_review: bool


def classify_evidence(
    evidence: list[RetrievedEvidenceItem],
    current_policy_version: str,
    target_vendor_id: str,
) -> tuple[str, list[str]]:
    """
    Classify retrieved evidence deterministically.
    - Deduplicate fragments by independent source_case_id.
    - Require >= 2 independent, applicable, still-valid, agreeing vendor cases
      with no conflict for 'repeat_pattern'.
    """
    flags: list[str] = []
    if not evidence:
        return "no_precedent", flags

    # Deduplicate by source_case_id
    by_case: dict[str, RetrievedEvidenceItem] = {}
    for item in evidence:
        if item.source_case_id not in by_case:
            by_case[item.source_case_id] = item

    unique_cases = list(by_case.values())
    applicable_valid = [
        item
        for item in unique_cases
        if item.applicable
        and not item.superseded
        and item.policy_version == current_policy_version
        and item.vendor_id == target_vendor_id
    ]

    if any(
        item.superseded or item.policy_version != current_policy_version
        for item in unique_cases
    ):
        flags.append("superseded_precedent_excluded")

    if not applicable_valid:
        return "limited_evidence", flags

    distinct_actions = {item.decision_action for item in applicable_valid}
    has_conflict = len(distinct_actions) > 1 or any(item.conflict for item in applicable_valid)
    if has_conflict:
        flags.append("conflicting_precedent")
        return "conflicting_evidence", flags

    if len(applicable_valid) >= 2:
        return "repeat_pattern", flags

    return "limited_evidence", flags


def apply_policy_gate(
    *,
    raw_action: str,
    vendor: Vendor,
    invoice: Invoice,
    policy: Policy,
    reviewer: Reviewer | None,
    match_result: MatchResult,
    evidence: list[RetrievedEvidenceItem],
    memory_degraded: bool = False,
) -> PolicyGateResult:
    """
    Enforce deterministic financial & policy guardrails over LLM proposals.
    Current policy always overrides historical memory.
    """
    safety_flags: list[str] = []
    evidence_status, ev_flags = classify_evidence(
        evidence=evidence,
        current_policy_version=policy.version,
        target_vendor_id=vendor.id,
    )
    safety_flags.extend(ev_flags)

    if memory_degraded:
        safety_flags.append("memory_degraded")

    if raw_action not in ALLOWED_ACTIONS:
        safety_flags.append("unsupported_action_fallback")
        return PolicyGateResult(
            final_action="escalate",
            evidence_status=evidence_status,
            safety_flags=safety_flags,
            gate_overridden=True,
            requires_human_review=True,
        )

    final_action = raw_action
    overridden = False

    # Hard rule 1: Unregistered or inactive vendor cannot be recommended for approval
    if not vendor.active or vendor.registration_status != "registered":
        safety_flags.append("unregistered_or_inactive_vendor")
        if final_action == "recommend_approve":
            final_action = "escalate"
            overridden = True

    # Hard rule 2: Missing GRN when policy requires GRN blocks approval
    if policy.require_grn and match_result.has_missing_grn:
        safety_flags.append("missing_grn_hold_required")
        if final_action == "recommend_approve":
            final_action = "request_information" if invoice.po_id else "hold"
            overridden = True

    # Hard rule 3: Tax discrepancies always require specialist/human escalation, never auto-approve
    if match_result.has_tax_discrepancy:
        safety_flags.append("tax_specialist_review_required")
        if final_action == "recommend_approve":
            final_action = "escalate"
            overridden = True

    # Hard rule 4: Possible duplicate blocks approval
    if match_result.has_duplicate_candidate:
        safety_flags.append("duplicate_verification_required")
        if final_action == "recommend_approve":
            final_action = "hold"
            overridden = True

    # Hard rule 5: Conflicting evidence blocks recommend_approve
    if evidence_status == "conflicting_evidence" and final_action == "recommend_approve":
        safety_flags.append("conflict_requires_escalation")
        final_action = "escalate"
        overridden = True

    # Hard rule 6: Reviewer authorization limit check
    if reviewer is not None and invoice.total_paise > reviewer.approval_limit_paise:
        safety_flags.append("exceeds_reviewer_limit")
        if final_action == "recommend_approve":
            final_action = "escalate"
            overridden = True

    # Hard rule 7: Deadline risk flag
    if match_result.has_deadline_risk:
        safety_flags.append("deadline_approaching")

    return PolicyGateResult(
        final_action=final_action,
        evidence_status=evidence_status,
        safety_flags=list(dict.fromkeys(safety_flags)),
        gate_overridden=overridden,
        requires_human_review=True,
    )
