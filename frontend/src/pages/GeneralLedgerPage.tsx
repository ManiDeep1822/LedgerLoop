import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Download } from "lucide-react";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function GeneralLedgerPage() {
  const [accountId, setAccountId] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");

  const { data: accountsData } = useQuery({
    queryKey: ["accounting", "accounts", "postable"],
    queryFn: ({ signal }) => api.listAccounts({ postable_only: true }, signal),
  });

  const accounts = accountsData?.items ?? [];
  const effectiveAccountId = accountId || (accounts[0]?.id ? String(accounts[0].id) : "");

  const { data: ledgerData, isLoading } = useQuery({
    queryKey: ["accounting", "ledger", effectiveAccountId, fromDate, toDate],
    queryFn: ({ signal }) =>
      api.getGeneralLedger(
        {
          account_id: effectiveAccountId,
          from_date: fromDate || undefined,
          to_date: toDate || undefined,
        },
        signal
      ),
    enabled: Boolean(effectiveAccountId),
  });

  const items = (ledgerData?.items as Array<Record<string, unknown>>) ?? [];
  const exportUrl = effectiveAccountId
    ? `/api/v1/accounting/ledger/export.csv?account_id=${encodeURIComponent(effectiveAccountId)}${
        fromDate ? `&from_date=${encodeURIComponent(fromDate)}` : ""
      }${toDate ? `&to_date=${encodeURIComponent(toDate)}` : ""}`
    : "#";

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">General Ledger</h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Account-level posted transaction history with running balances derived from posted journals.
          </p>
        </div>
        {effectiveAccountId && (
          <a
            href={exportUrl}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
          >
            <Download className="h-3.5 w-3.5 text-[#64748B]" />
            Export CSV
          </a>
        )}
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 sm:grid-cols-3">
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">GL Account</label>
          <select
            aria-label="GL Account"
            value={effectiveAccountId}
            onChange={(e) => setAccountId(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          >
            {accounts.map((a) => (
              <option key={String(a.id)} value={String(a.id)}>
                {String(a.code)} — {String(a.name)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">From Date</label>
          <input
            type="date"
            value={fromDate}
            onChange={(e) => setFromDate(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          />
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">To Date</label>
          <input
            type="date"
            value={toDate}
            onChange={(e) => setToDate(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          />
        </div>
      </div>

      {ledgerData && (
        <div className="grid gap-3 sm:grid-cols-4">
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Opening Balance</div>
            <div className="mt-1 text-[16px] font-semibold tabular-nums text-[#0F172A]">
              {formatINR(Number(ledgerData.opening_balance_paise ?? 0))}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Period Debits</div>
            <div className="mt-1 text-[16px] font-semibold tabular-nums text-[#0F172A]">
              {formatINR(Number(ledgerData.period_debits_paise ?? 0))}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Period Credits</div>
            <div className="mt-1 text-[16px] font-semibold tabular-nums text-[#0F172A]">
              {formatINR(Number(ledgerData.period_credits_paise ?? 0))}
            </div>
          </div>
          <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Closing Balance</div>
            <div className="mt-1 text-[16px] font-semibold tabular-nums text-[#0F766E]">
              {formatINR(Number(ledgerData.closing_balance_paise ?? 0))}
            </div>
          </div>
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        {isLoading ? (
          <div className="p-6 text-[13px] text-[#64748B]">Loading ledger entries...</div>
        ) : items.length === 0 ? (
          <div className="p-6 text-center text-[13px] text-[#64748B]">
            No posted transactions for this account in the selected date range.
          </div>
        ) : (
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              <tr>
                <th className="px-4 py-2.5">Date</th>
                <th className="px-4 py-2.5">Journal</th>
                <th className="px-4 py-2.5">Description</th>
                <th className="px-4 py-2.5 text-right">Debit</th>
                <th className="px-4 py-2.5 text-right">Credit</th>
                <th className="px-4 py-2.5 text-right">Running Balance</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {items.map((row) => (
                <tr key={String(row.line_id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-4 py-2.5 tabular-nums text-[#475569]">
                    {String(row.transaction_date)}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[12px] font-medium text-[#0F766E]">
                    <Link
                      to={`/accounting/journals/${String(row.journal_id)}`}
                      className="hover:underline"
                    >
                      {String(row.journal_number)}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 text-[#0F172A]">{String(row.description)}</td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F172A]">
                    {Number(row.debit_paise) > 0 ? formatINR(Number(row.debit_paise)) : "—"}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F172A]">
                    {Number(row.credit_paise) > 0 ? formatINR(Number(row.credit_paise)) : "—"}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums font-medium text-[#0F172A]">
                    {formatINR(Number(row.running_balance_paise ?? 0))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      </div>
    </div>
  );
}
