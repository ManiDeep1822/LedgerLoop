import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function CashFlowPage() {
  const [fromDate, setFromDate] = useState("2026-04-01");
  const [toDate, setToDate] = useState("2027-03-31");
  const { data, isLoading } = useQuery({
    queryKey: ["cash-flow", fromDate, toDate],
    queryFn: ({ signal }) => api.getCashFlow(fromDate, toDate, signal),
  });

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Cash Flow Statement (Direct Method)
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            GL Cash Reconciliation:{" "}
            {data?.reconciles_with_gl ? "Reconciled" : "Variance detected"} · Excluded Internal
            Transfers: {formatINR(Number(data?.excluded_internal_transfers_paise ?? 0))}
          </p>
        </div>
        <a
          href={`/api/v1/reports/cash-flow?from_date=${fromDate}&to_date=${toDate}&format=csv`}
          className="rounded border border-[#CBD5E1] bg-white px-3 py-1.5 text-[13px]"
        >
          Export CSV
        </a>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="flex gap-2 text-[13px]">
        <input
          type="date"
          value={fromDate}
          onChange={(e) => setFromDate(e.target.value)}
          className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1"
        />
        <input
          type="date"
          value={toDate}
          onChange={(e) => setToDate(e.target.value)}
          className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1"
        />
      </div>

      {isLoading ? (
        <div className="text-[13px] text-[#64748B]">Loading cash flow...</div>
      ) : (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase text-[#64748B]">Opening Cash</div>
            <div className="mt-1 text-[18px] font-semibold tabular-nums">
              {formatINR(Number(data?.opening_cash_paise ?? 0))}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase text-[#64748B]">Operating Net</div>
            <div className="mt-1 text-[18px] font-semibold tabular-nums">
              {formatINR(Number(data?.net_operating_paise ?? 0))}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase text-[#64748B]">Investing + Financing</div>
            <div className="mt-1 text-[18px] font-semibold tabular-nums">
              {formatINR(
                Number(data?.net_investing_paise ?? 0) + Number(data?.net_financing_paise ?? 0)
              )}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase text-[#64748B]">Closing Cash</div>
            <div className="mt-1 text-[18px] font-semibold tabular-nums">
              {formatINR(Number(data?.closing_cash_paise ?? 0))}
            </div>
          </div>
        </div>
      )}
      </div>
    </div>
  );
}
