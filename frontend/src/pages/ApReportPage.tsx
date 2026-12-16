import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ApReportPage() {
  const { data } = useQuery({
    queryKey: ["reports", "accounts-payable"],
    queryFn: ({ signal }) => api.getApReport(signal),
  });

  const recon = (data?.reconciliation as Record<string, unknown> | undefined) ?? {};
  const aging = (data?.aging as Record<string, unknown> | undefined) ?? {};
  const isReconciled = Boolean(recon.is_reconciled);

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Accounts Payable &amp; GL Reconciliation Report
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Reconciles open AP subledger liabilities against GL Account {String(recon.ap_account_code ?? "2100")}.
          </p>
        </div>
        <span
          className={`rounded px-2.5 py-1 text-[12px] font-semibold ${
            isReconciled ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700"
          }`}
        >
          {isReconciled ? "AP Subledger Reconciled" : "Reconciliation Variance"}
        </span>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-[12px] text-[#64748B]">GL 2100 Closing Balance</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums">
            {formatINR(Number(recon.gl_closing_balance_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-[12px] text-[#64748B]">AP Subledger Outstanding</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums text-[#0F766E]">
            {formatINR(Number(recon.subledger_outstanding_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-[12px] text-[#64748B]">Variance</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums">
            {formatINR(Number(recon.variance_paise ?? 0))}
          </div>
        </div>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px]">
        <div className="font-semibold text-[#0F172A]">
          Total Aging Outstanding: {formatINR(Number(aging.total_outstanding_paise ?? 0))}
        </div>
      </div>
      </div>
    </div>
  );
}
