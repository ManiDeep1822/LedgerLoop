import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function BalanceSheetPage() {
  const [asOf, setAsOf] = useState("2026-12-16");
  const [drillAcct, setDrillAcct] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["balance-sheet", asOf],
    queryFn: ({ signal }) => api.getBalanceSheet(asOf, undefined, signal),
  });
  const { data: drillData } = useQuery({
    queryKey: ["drilldown", drillAcct],
    queryFn: ({ signal }) => api.getAccountDrilldown(drillAcct, signal),
    enabled: Boolean(drillAcct) && drillAcct !== "CURRENT_PERIOD_EARNINGS",
  });

  const p = (data?.primary ?? {}) as Record<string, unknown>;
  const sections: Array<[string, Array<Record<string, unknown>>]> = [
    ["Current Assets", (p.current_assets as Array<Record<string, unknown>>) ?? []],
    ["Non-Current Assets", (p.non_current_assets as Array<Record<string, unknown>>) ?? []],
    ["Current Liabilities", (p.current_liabilities as Array<Record<string, unknown>>) ?? []],
    ["Non-Current Liabilities", (p.non_current_liabilities as Array<Record<string, unknown>>) ?? []],
    ["Equity", (p.equity as Array<Record<string, unknown>>) ?? []],
  ];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">Balance Sheet</h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Assets = Liabilities + Equity:{" "}
            {p.equation_balanced ? "Balanced (0 variance)" : `Diff ${String(p.equation_diff_paise ?? 0)}`}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input
            type="date"
            value={asOf}
            onChange={(e) => setAsOf(e.target.value)}
            className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-[13px]"
          />
          <a
            href={`/api/v1/reports/balance-sheet?as_of=${asOf}&format=csv`}
            className="rounded border border-[#CBD5E1] bg-white px-3 py-1.5 text-[13px]"
          >
            Export CSV
          </a>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Total Assets</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(p.total_assets_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Total Liabilities</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(p.total_liabilities_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Total Equity</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(p.total_equity_paise ?? 0))}
          </div>
        </div>
      </div>

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Section</th>
              <th className="px-3 py-2.5">Code</th>
              <th className="px-3 py-2.5">Account</th>
              <th className="px-3 py-2.5 text-right">Balance</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <tr>
                <td colSpan={4} className="px-3 py-6 text-center text-[#64748B]">
                  Computing balance sheet...
                </td>
              </tr>
            ) : (
              sections.flatMap(([sec, rows]) =>
                rows.map((r) => (
                  <tr
                    key={`${sec}-${r.account_id}`}
                    onClick={() => setDrillAcct(String(r.account_id))}
                    className="cursor-pointer hover:bg-[#F8FAFC]"
                  >
                    <td className="px-3 py-2 text-[#64748B]">{sec}</td>
                    <td className="px-3 py-2 font-mono text-[12px]">{String(r.code)}</td>
                    <td className="px-3 py-2 font-medium text-[#2563EB]">{String(r.name)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {formatINR(Number(r.balance_paise))}
                    </td>
                  </tr>
                ))
              )
            )}
          </tbody>
        </table>
      </div>

      {drillAcct && drillData && (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-2">
          <div className="text-[13px] font-semibold text-[#0F172A]">
            Journal Drill-Down
          </div>
          {((drillData.items as Array<Record<string, unknown>>) ?? []).map((it) => (
            <div key={String(it.journal_id)} className="flex justify-between text-[12px]">
              <span>
                {String(it.transaction_date)} · {String(it.journal_number)} ·{" "}
                {String(it.description)}
              </span>
              <span className="tabular-nums">
                DR {formatINR(Number(it.debit_paise))} / CR {formatINR(Number(it.credit_paise))}
              </span>
            </div>
          ))}
        </div>
      )}
      </div>
    </div>
  );
}
