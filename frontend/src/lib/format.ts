import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatINR(paise: number): string {
  const rupees = paise / 100;
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: paise % 100 === 0 ? 0 : 2,
  }).format(rupees);
}

export function formatShortDate(iso: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-IN", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatDateTime(iso: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-IN", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const LABEL_MAP: Record<string, string> = {
  rate_variance: "Rate variance",
  missing_grn: "Missing GRN",
  possible_duplicate: "Possible duplicate",
  extra_charge: "Extra charge",
  tax_discrepancy: "Tax discrepancy",
  deadline_risk: "Deadline risk",
  matched: "Matched",
  open: "Open",
  under_review: "Under review",
  awaiting_information: "Awaiting info",
  escalated: "Escalated",
  resolved: "Resolved",
  recommend_approve: "Recommend approval",
  hold: "Hold",
  request_information: "Request information",
  reject_duplicate: "Reject duplicate",
  prioritise_payment_review: "Prioritize payment review",
  escalate: "Escalate",
  no_precedent: "No precedent",
  limited_evidence: "Limited evidence",
  repeat_pattern: "Repeat pattern",
  conflicting_evidence: "Conflicting evidence",
};

export function formatLabel(key: string | null | undefined): string {
  if (!key) return "—";
  return LABEL_MAP[key] ?? key.replace(/_/g, " ");
}
