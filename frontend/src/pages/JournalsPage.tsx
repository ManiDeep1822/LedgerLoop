import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { Plus, Trash2 } from "lucide-react";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

interface LineDraft {
  account_id: string;
  debit_inr: string;
  credit_inr: string;
  description: string;
}

function toPaise(val: string): number {
  const num = Number(val);
  if (!Number.isFinite(num) || num <= 0) return 0;
  return Math.round(num * 100);
}

export function JournalsPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [statusFilter, setStatusFilter] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [journalType, setJournalType] = useState("manual");
  const [txDate, setTxDate] = useState("2026-04-15");
  const [periodId, setPeriodId] = useState("");
  const [description, setDescription] = useState("");
  const [currency, setCurrency] = useState("INR");
  const [exchangeRate, setExchangeRate] = useState("1.000000");
  const [lines, setLines] = useState<LineDraft[]>([
    { account_id: "", debit_inr: "", credit_inr: "", description: "" },
    { account_id: "", debit_inr: "", credit_inr: "", description: "" },
  ]);

  const { data: journalsData, isLoading } = useQuery({
    queryKey: ["accounting", "journals", statusFilter],
    queryFn: ({ signal }) =>
      api.listJournals({ status: statusFilter || undefined, page: 1, page_size: 50 }, signal),
  });

  const { data: accountsData } = useQuery({
    queryKey: ["accounting", "accounts", "postable"],
    queryFn: ({ signal }) => api.listAccounts({ postable_only: true, status: "active" }, signal),
  });

  const { data: periodsData } = useQuery({
    queryKey: ["accounting", "periods", "open"],
    queryFn: ({ signal }) => api.listPeriods("open", signal),
  });

  const accounts = accountsData?.items ?? [];
  const periods = periodsData?.items ?? [];
  const effectivePeriodId = periodId || (periods[0]?.id ? String(periods[0].id) : "");

  const totals = useMemo(() => {
    let debit = 0;
    let credit = 0;
    let validLines = true;
    for (const ln of lines) {
      const d = toPaise(ln.debit_inr);
      const c = toPaise(ln.credit_inr);
      if (!ln.account_id || (d > 0 && c > 0) || (d === 0 && c === 0)) {
        validLines = false;
      }
      debit += d;
      credit += c;
    }
    return {
      debit,
      credit,
      diff: debit - credit,
      isBalanced: validLines && lines.length >= 2 && debit > 0 && debit === credit,
    };
  }, [lines]);

  const createMut = useMutation({
    mutationFn: async (andPost: boolean) => {
      const payload = {
        journal_type: journalType,
        transaction_date: txDate,
        period_id: effectivePeriodId,
        description,
        currency,
        exchange_rate: exchangeRate,
        lines: lines.map((ln) => ({
          account_id: ln.account_id,
          debit_paise: toPaise(ln.debit_inr),
          credit_paise: toPaise(ln.credit_inr),
          description: ln.description,
        })),
      };
      const created = await api.createJournal(payload);
      if (andPost) {
        return api.postJournal(String(created.id), false);
      }
      return created;
    },
    onSuccess: (j) => {
      setErrorMsg(null);
      setShowCreate(false);
      qc.invalidateQueries({ queryKey: ["accounting"] });
      navigate(`/accounting/journals/${String(j.id)}`);
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const journals = journalsData?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Journal Entries
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Manual, opening balance, adjustment, and reversal journals with live double-entry validation.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate(true)}
          className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[#0D9488]"
        >
          New Journal
        </button>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}

      <div className="flex items-center gap-3 rounded-lg border border-[#E2E8F0] bg-white px-4 py-3">
        <select
          aria-label="Filter by journal status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[13px] text-[#0F172A]"
        >
          <option value="">All statuses</option>
          <option value="draft">Draft</option>
          <option value="posted">Posted</option>
          <option value="reversed">Reversed</option>
        </select>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        {isLoading ? (
          <div className="p-6 text-[13px] text-[#64748B]">Loading journals...</div>
        ) : journals.length === 0 ? (
          <div className="p-6 text-center text-[13px] text-[#64748B]">
            No journal entries found.
          </div>
        ) : (
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              <tr>
                <th className="px-4 py-2.5">Number</th>
                <th className="px-4 py-2.5">Date</th>
                <th className="px-4 py-2.5">Type</th>
                <th className="px-4 py-2.5">Description</th>
                <th className="px-4 py-2.5 text-right">Debit (INR)</th>
                <th className="px-4 py-2.5 text-right">Credit (INR)</th>
                <th className="px-4 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {journals.map((j) => (
                <tr key={String(j.id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-4 py-2.5 font-mono text-[12px] font-medium text-[#0F766E]">
                    <Link to={`/accounting/journals/${String(j.id)}`} className="hover:underline">
                      {String(j.journal_number)}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 text-[#475569] tabular-nums">
                    {String(j.transaction_date)}
                  </td>
                  <td className="px-4 py-2.5 capitalize text-[#475569]">
                    {String(j.journal_type).replace("_", " ")}
                  </td>
                  <td className="px-4 py-2.5 text-[#0F172A]">{String(j.description)}</td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F172A]">
                    {formatINR(Number(j.total_functional_debit_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F172A]">
                    {formatINR(Number(j.total_functional_credit_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`inline-flex rounded px-2 py-0.5 text-[11px] font-medium ${
                        j.status === "posted"
                          ? "bg-emerald-50 text-emerald-700"
                          : j.status === "reversed"
                            ? "bg-amber-50 text-amber-700"
                            : "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {String(j.status)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
          <div className="max-h-[90vh] w-full max-w-3xl overflow-y-auto rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-lg">
            <div className="flex items-center justify-between">
              <h2 className="text-[16px] font-semibold text-[#0F172A]">Create Journal Entry</h2>
              <span
                className={`rounded px-2.5 py-0.5 text-[12px] font-medium tabular-nums ${
                  totals.isBalanced
                    ? "bg-emerald-50 text-emerald-700"
                    : "bg-amber-50 text-amber-700"
                }`}
              >
                {totals.isBalanced
                  ? `Balanced · ${formatINR(totals.debit)}`
                  : `Out of balance · Diff ${formatINR(Math.abs(totals.diff))}`}
              </span>
            </div>

            <div className="mt-4 grid gap-3 sm:grid-cols-4">
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Type</label>
                <select
                  value={journalType}
                  onChange={(e) => setJournalType(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
                >
                  <option value="manual">Manual</option>
                  <option value="opening_balance">Opening Balance</option>
                  <option value="adjustment">Adjustment</option>
                </select>
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Date</label>
                <input
                  type="date"
                  value={txDate}
                  onChange={(e) => setTxDate(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
                />
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Open Period</label>
                <select
                  value={effectivePeriodId}
                  onChange={(e) => setPeriodId(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
                >
                  {periods.length === 0 ? (
                    <option value="">No open period</option>
                  ) : (
                    periods.map((p) => (
                      <option key={String(p.id)} value={String(p.id)}>
                        {String(p.name)}
                      </option>
                    ))
                  )}
                </select>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div>
                  <label className="block text-[12px] font-medium text-[#475569]">Currency</label>
                  <input
                    value={currency}
                    onChange={(e) => setCurrency(e.target.value.toUpperCase())}
                    className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
                  />
                </div>
                <div>
                  <label className="block text-[12px] font-medium text-[#475569]">FX Rate</label>
                  <input
                    value={exchangeRate}
                    onChange={(e) => setExchangeRate(e.target.value)}
                    className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px] tabular-nums"
                  />
                </div>
              </div>
            </div>

            <div className="mt-3">
              <label className="block text-[12px] font-medium text-[#475569]">Description</label>
              <input
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="e.g. Monthly office rent accrual"
                className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
              />
            </div>

            <div className="mt-4 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-[12px] font-semibold uppercase tracking-wider text-[#64748B]">
                  Journal Lines
                </span>
                <button
                  type="button"
                  onClick={() =>
                    setLines((prev) => [
                      ...prev,
                      { account_id: "", debit_inr: "", credit_inr: "", description: "" },
                    ])
                  }
                  className="inline-flex items-center gap-1 text-[12px] font-medium text-[#0F766E] hover:underline"
                >
                  <Plus className="h-3.5 w-3.5" /> Add line
                </button>
              </div>

              {lines.map((ln, idx) => (
                <div key={idx} className="grid grid-cols-12 gap-2 items-center">
                  <select
                    aria-label={`Line ${idx + 1} account`}
                    value={ln.account_id}
                    onChange={(e) =>
                      setLines((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, account_id: e.target.value } : item
                        )
                      )
                    }
                    className="col-span-5 rounded-md border border-[#E2E8F0] px-2 py-1.5 text-[13px]"
                  >
                    <option value="">Select GL account</option>
                    {accounts.map((a) => (
                      <option key={String(a.id)} value={String(a.id)}>
                        {String(a.code)} — {String(a.name)}
                      </option>
                    ))}
                  </select>
                  <input
                    aria-label={`Line ${idx + 1} debit`}
                    type="number"
                    min="0"
                    step="0.01"
                    placeholder="Debit"
                    value={ln.debit_inr}
                    onChange={(e) =>
                      setLines((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, debit_inr: e.target.value, credit_inr: "" } : item
                        )
                      )
                    }
                    className="col-span-3 rounded-md border border-[#E2E8F0] px-2 py-1.5 text-right text-[13px] tabular-nums"
                  />
                  <input
                    aria-label={`Line ${idx + 1} credit`}
                    type="number"
                    min="0"
                    step="0.01"
                    placeholder="Credit"
                    value={ln.credit_inr}
                    onChange={(e) =>
                      setLines((prev) =>
                        prev.map((item, i) =>
                          i === idx ? { ...item, credit_inr: e.target.value, debit_inr: "" } : item
                        )
                      )
                    }
                    className="col-span-3 rounded-md border border-[#E2E8F0] px-2 py-1.5 text-right text-[13px] tabular-nums"
                  />
                  <button
                    type="button"
                    disabled={lines.length <= 2}
                    onClick={() => setLines((prev) => prev.filter((_, i) => i !== idx))}
                    className="col-span-1 flex justify-center text-[#64748B] hover:text-red-600 disabled:opacity-30"
                    aria-label={`Remove line ${idx + 1}`}
                  >
                    <Trash2 className="h-4 w-4" />
                  </button>
                </div>
              ))}
            </div>

            <div className="mt-5 flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px] font-medium text-[#475569]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => createMut.mutate(false)}
                disabled={!description.trim() || !effectivePeriodId || createMut.isPending}
                className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A] disabled:opacity-50"
              >
                Save Draft
              </button>
              <button
                type="button"
                onClick={() => createMut.mutate(true)}
                disabled={
                  !totals.isBalanced || !description.trim() || !effectivePeriodId || createMut.isPending
                }
                className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
              >
                Save &amp; Post
              </button>
            </div>
          </div>
        </div>
      )}
      </div>
    </div>
  );
}
