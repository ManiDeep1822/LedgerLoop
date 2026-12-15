import { cn, formatLabel } from "@/lib/format";

const TONE_MAP: Record<string, string> = {
  // Statuses
  open: "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]",
  under_review: "border-[#BAE6FD] bg-[#F0F9FF] text-[#0369A1]",
  awaiting_information: "border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]",
  escalated: "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]",
  resolved: "border-[#BBF7D0] bg-[#F0FDF4] text-[#166534]",
  // Severities
  low: "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]",
  medium: "border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]",
  high: "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]",
  // Memory sync
  pending: "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]",
  processing: "border-[#FDE68A] bg-[#FFFBEB] text-[#92400E]",
  synchronized: "border-[#BBF7D0] bg-[#F0FDF4] text-[#166534]",
  failed: "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]",
  // Evidence
  repeat_pattern: "border-[#BBF7D0] bg-[#F0FDF4] text-[#166534]",
  limited_evidence: "border-[#E2E8F0] bg-[#F8FAFC] text-[#475569]",
  no_precedent: "border-[#E2E8F0] bg-[#F8FAFC] text-[#64748B]",
  conflicting_evidence: "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]",
};

export function StatusBadge({
  value,
  label,
  className,
}: {
  value: string;
  label?: string;
  className?: string;
}) {
  const tone = TONE_MAP[value] ?? "border-[#E2E8F0] bg-[#F1F5F9] text-[#475569]";
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        tone,
        className
      )}
    >
      {label ?? formatLabel(value)}
    </span>
  );
}
