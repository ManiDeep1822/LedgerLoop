import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ProfitLossPage() {
  const [fromDate, setFromDate] = useState("2026-04-01");
  const [toDate, setToDate] = useState("2027-03-31");
  const { data, isLoading } = useQuery({
    queryKey: ["profit-loss", fromDate, toDate],
    queryFn: ({ signal }) => api.getProfitLoss(fromDate, toDate, signal),
  });

  const p = (data?.primary ?? {}) as Record<string, unknown>;
  const rows: Array<[string, Array<Record<string, unknown>>]> = [
    ["Revenue", (p.revenue as Array<Record<string, unknown>>) ?? []],
    ["Direct Costs", (p.direct_costs as Array<Record<string, unknown>>) ?? []],
    ["Operating Expenses", (p.operating_expenses as Array<Record<string, unknown>>) ?? []],
    ["Finance Costs", (p.finance_costs as Array<Record<string, unknown>>) ?? []],
    ["Tax Expense", (p.tax_expense as Array<Record<string, unknown>>) ?? []],
  ];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Profit &amp; Loss Statement
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Posted income and expense accounts without fabricated estimates.
          </p>
        </div>
        <div className="flex items-center gap-2 text-[13px]">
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
          <a
            href={`/api/v1/reports/profit-loss?from_date=${fromDate}&to_date=${toDate}&format=csv`}
            className="rounded border border-[#CBD5E1] bg-white px-3 py-1"
          >
            Export CSV
          </a>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Total Revenue</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(p.total_revenue_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Gross Profit</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(p.gross_profit_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Net Profit / (Loss)</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(p.net_profit_paise ?? 0))}
          </div>
        </div>
      </div>

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Category</th>
              <th className="px-3 py-2.5">Code</th>
              <th className="px-3 py-2.5">Account</th>
              <th className="px-3 py-2.5 text-right">Amount</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <tr>
                <td colSpan={4} className="px-3 py-6 text-center text-[#64748B]">
                  Computing P&amp;L...
                </td>
              </tr>
            ) : (
              rows.flatMap(([cat, items]) =>
                items.map((r) => (
                  <tr key={`${cat}-${r.account_id}`}>
                    <td className="px-3 py-2 text-[#64748B]">{cat}</td>
                    <td className="px-3 py-2 font-mono text-[12px]">{String(r.code)}</td>
                    <td className="px-3 py-2 font-medium">{String(r.name)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {formatINR(Number(r.amount_paise))}
                    </td>
                  </tr>
                ))
              )
            )}
          </tbody>
        </table>
      </div>
      </div>
    </div>
  );
}
