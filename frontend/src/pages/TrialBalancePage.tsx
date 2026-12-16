import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function TrialBalancePage() {
  const [periodId, setPeriodId] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");

  const { data: periodsData } = useQuery({
    queryKey: ["accounting", "periods"],
    queryFn: ({ signal }) => api.listPeriods(undefined, signal),
  });

  const { data: tb, isLoading } = useQuery({
    queryKey: ["accounting", "trial-balance", periodId, fromDate, toDate],
    queryFn: ({ signal }) =>
      api.getTrialBalance(
        {
          period_id: periodId || undefined,
          from_date: !periodId && fromDate ? fromDate : undefined,
          to_date: !periodId && toDate ? toDate : undefined,
        },
        signal
      ),
  });

  const periods = periodsData?.items ?? [];
  const rows = (tb?.rows as Array<Record<string, unknown>>) ?? [];
  const isBalanced = (tb?.is_balanced as boolean | undefined) ?? true;
  const summary = (tb?.summary as Record<string, number> | undefined) ?? {};

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">Trial Balance</h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Database-derived balances from posted journals only; draft entries are excluded.
          </p>
        </div>
        <span
          className={`rounded px-2.5 py-1 text-[12px] font-semibold ${
            isBalanced ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700"
          }`}
        >
          {isBalanced ? "Trial Balance Reconciled" : "Out of Balance"}
        </span>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 sm:grid-cols-3">
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">Accounting Period</label>
          <select
            aria-label="Accounting Period"
            value={periodId}
            onChange={(e) => setPeriodId(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          >
            <option value="">All dates / custom range</option>
            {periods.map((p) => (
              <option key={String(p.id)} value={String(p.id)}>
                {String(p.name)} ({String(p.status)})
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">From Date</label>
          <input
            type="date"
            disabled={Boolean(periodId)}
            value={fromDate}
            onChange={(e) => setFromDate(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px] disabled:bg-slate-50"
          />
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">To Date</label>
          <input
            type="date"
            disabled={Boolean(periodId)}
            value={toDate}
            onChange={(e) => setToDate(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px] disabled:bg-slate-50"
          />
        </div>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        {isLoading ? (
          <div className="p-6 text-[13px] text-[#64748B]">Computing trial balance...</div>
        ) : rows.length === 0 ? (
          <div className="p-6 text-center text-[13px] text-[#64748B]">
            No posted activity in the selected period.
          </div>
        ) : (
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              <tr>
                <th className="px-4 py-2.5">Code</th>
                <th className="px-4 py-2.5">Account Name</th>
                <th className="px-4 py-2.5 text-right">Opening</th>
                <th className="px-4 py-2.5 text-right">Period Debit</th>
                <th className="px-4 py-2.5 text-right">Period Credit</th>
                <th className="px-4 py-2.5 text-right">Closing Debit</th>
                <th className="px-4 py-2.5 text-right">Closing Credit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {rows.map((r) => (
                <tr key={String(r.account_id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-4 py-2.5 font-mono text-[12px] text-[#475569]">
                    {String(r.code)}
                  </td>
                  <td className="px-4 py-2.5 font-medium text-[#0F172A]">{String(r.name)}</td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#475569]">
                    {formatINR(Number(r.opening_balance_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F172A]">
                    {formatINR(Number(r.period_debit_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F172A]">
                    {formatINR(Number(r.period_credit_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums font-medium text-[#0F172A]">
                    {Number(r.closing_debit_paise) > 0
                      ? formatINR(Number(r.closing_debit_paise))
                      : "—"}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums font-medium text-[#0F172A]">
                    {Number(r.closing_credit_paise) > 0
                      ? formatINR(Number(r.closing_credit_paise))
                      : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot className="border-t border-[#E2E8F0] bg-[#F8FAFC] font-semibold text-[#0F172A]">
              <tr>
                <td colSpan={3} className="px-4 py-2.5 text-right text-[12px] uppercase text-[#64748B]">
                  Totals
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(tb?.total_period_debit_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(tb?.total_period_credit_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F766E]">
                  {formatINR(Number(tb?.total_closing_debit_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F766E]">
                  {formatINR(Number(tb?.total_closing_credit_paise ?? 0))}
                </td>
              </tr>
            </tfoot>
          </table>
        )}
      </div>

      {tb && (
        <div className="grid gap-3 sm:grid-cols-4">
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Total Income</div>
            <div className="mt-1 text-[15px] font-semibold tabular-nums text-[#0F172A]">
              {formatINR(summary.total_income_paise ?? 0)}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Total Expenses</div>
            <div className="mt-1 text-[15px] font-semibold tabular-nums text-[#0F172A]">
              {formatINR(summary.total_expense_paise ?? 0)}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Net Profit</div>
            <div className="mt-1 text-[15px] font-semibold tabular-nums text-[#0F766E]">
              {formatINR(summary.net_profit_paise ?? 0)}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Total Assets</div>
            <div className="mt-1 text-[15px] font-semibold tabular-nums text-[#0F172A]">
              {formatINR(summary.total_assets_paise ?? 0)}
            </div>
          </div>
        </div>
      )}
      </div>
    </div>
  );
}
