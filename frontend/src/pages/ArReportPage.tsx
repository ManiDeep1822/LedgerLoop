import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ArReportPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["ar-report"],
    queryFn: ({ signal }) => api.getArReport(signal),
  });
  const { data: reconData } = useQuery({
    queryKey: ["recon-summary"],
    queryFn: ({ signal }) => api.getReconSummary(signal),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading AR report...</div>;
  const gl = (data?.gl_reconciliation ?? {}) as Record<string, Record<string, unknown>>;
  const ar = gl.ar ?? {};
  const ap = gl.ap ?? {};
  const recon = reconData ?? {};

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Accounts Receivable &amp; Reconciliation Report
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Database-derived AP/AR GL control reconciliation and bank statement summary.
          </p>
        </div>
        <a
          href="/api/v1/reports/accounts-receivable?format=csv"
          className="rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
        >
          Export AR CSV
        </a>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-1">
          <div className="text-[12px] font-semibold uppercase text-[#64748B]">
            AR Control (1200) Reconciliation
          </div>
          <div className="text-[14px] tabular-nums">
            Subledger: {formatINR(Number(ar.subledger_outstanding_paise ?? 0))}
          </div>
          <div className="text-[14px] tabular-nums">
            GL 1200: {formatINR(Number(ar.gl_1200_balance_paise ?? 0))}
          </div>
          <div className="text-[13px] font-medium text-[#15803D]">
            {ar.reconciled ? "Reconciled (0 variance)" : `Variance ${String(ar.variance_paise)}`}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-1">
          <div className="text-[12px] font-semibold uppercase text-[#64748B]">
            AP Control (2100) Reconciliation
          </div>
          <div className="text-[14px] tabular-nums">
            Subledger: {formatINR(Number(ap.subledger_outstanding_paise ?? 0))}
          </div>
          <div className="text-[14px] tabular-nums">
            GL 2100: {formatINR(Number(ap.gl_2100_balance_paise ?? 0))}
          </div>
          <div className="text-[13px] font-medium text-[#15803D]">
            {ap.reconciled ? "Reconciled (0 variance)" : `Variance ${String(ap.variance_paise)}`}
          </div>
        </div>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-1">
        <div className="text-[12px] font-semibold uppercase text-[#64748B]">
          Bank Reconciliation Summary
        </div>
        <div className="text-[13px]">
          Statements: {String(recon.statements_count ?? 0)} · Confirmed Lines:{" "}
          {String(recon.confirmed_lines ?? 0)} · Unmatched Lines:{" "}
          {String(recon.unmatched_lines_count ?? 0)} · Unmatched Amount:{" "}
          {formatINR(Number(recon.unmatched_amount_paise ?? 0))}
        </div>
      </div>
      </div>
    </div>
  );
}
