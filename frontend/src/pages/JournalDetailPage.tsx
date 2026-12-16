import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function JournalDetailPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [showReverse, setShowReverse] = useState(false);
  const [reversalDate, setReversalDate] = useState("2026-04-16");
  const [reversalPeriodId, setReversalPeriodId] = useState("");
  const [reversalReason, setReversalReason] = useState("");

  const { data: journal, isLoading } = useQuery({
    queryKey: ["accounting", "journal", id],
    queryFn: ({ signal }) => api.getJournal(id, signal),
    enabled: Boolean(id),
  });

  const { data: periodsData } = useQuery({
    queryKey: ["accounting", "periods", "open"],
    queryFn: ({ signal }) => api.listPeriods("open", signal),
  });

  const postMut = useMutation({
    mutationFn: () => api.postJournal(id, false),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["accounting"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const openPeriods = periodsData?.items ?? [];
  const effectiveRevPeriod =
    reversalPeriodId ||
    (journal?.period_id ? String(journal.period_id) : "") ||
    (openPeriods[0]?.id ? String(openPeriods[0].id) : "");

  const reverseMut = useMutation({
    mutationFn: () =>
      api.reverseJournal(id, {
        reversal_date: reversalDate,
        period_id: effectiveRevPeriod,
        description: reversalReason || undefined,
      }),
    onSuccess: (res) => {
      setErrorMsg(null);
      setShowReverse(false);
      qc.invalidateQueries({ queryKey: ["accounting"] });
      navigate(`/accounting/journals/${String(res.reversal.id)}`);
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  if (isLoading) {
    return <div className="p-6 text-[13px] text-[#64748B]">Loading journal...</div>;
  }
  if (!journal) {
    return <div className="p-6 text-[13px] text-red-600">Journal not found.</div>;
  }

  const lines = (journal.lines as Array<Record<string, unknown>>) ?? [];
  const isBalanced = Boolean(journal.is_balanced);

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="font-mono text-[20px] font-semibold text-[#0F172A]">
              {String(journal.journal_number)}
            </h1>
            <span
              className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                journal.status === "posted"
                  ? "bg-emerald-50 text-emerald-700"
                  : journal.status === "reversed"
                    ? "bg-amber-50 text-amber-700"
                    : "bg-slate-100 text-slate-700"
              }`}
            >
              {String(journal.status)}
            </span>
            {journal.status !== "draft" && (
              <span className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[11px] text-[#475569]">
                Immutable
              </span>
            )}
          </div>
          <p className="mt-0.5 text-[13px] text-[#475569]">{String(journal.description)}</p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/accounting/journals"
            className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
          >
            All Journals
          </Link>
          {journal.status === "draft" && (
            <button
              type="button"
              disabled={!isBalanced || postMut.isPending}
              onClick={() => postMut.mutate()}
              className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
            >
              Post Journal
            </button>
          )}
          {journal.status === "posted" && (
            <button
              type="button"
              onClick={() => setShowReverse(true)}
              className="rounded-md border border-amber-300 bg-amber-50 px-3 py-1.5 text-[13px] font-medium text-amber-800 hover:bg-amber-100"
            >
              Reverse Journal
            </button>
          )}
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}

      <div className="grid gap-4 rounded-lg border border-[#E2E8F0] bg-white p-4 sm:grid-cols-4 text-[13px]">
        <div>
          <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Date</div>
          <div className="mt-1 font-medium text-[#0F172A] tabular-nums">
            {String(journal.transaction_date)}
          </div>
        </div>
        <div>
          <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Type</div>
          <div className="mt-1 capitalize font-medium text-[#0F172A]">
            {String(journal.journal_type).replace("_", " ")}
          </div>
        </div>
        <div>
          <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Currency / FX</div>
          <div className="mt-1 font-medium text-[#0F172A] tabular-nums">
            {String(journal.currency)} @ {String(journal.exchange_rate)}
          </div>
        </div>
        <div>
          <div className="text-[11px] uppercase tracking-wider text-[#64748B]">Balance Check</div>
          <div
            className={`mt-1 font-medium ${isBalanced ? "text-emerald-700" : "text-amber-700"}`}
          >
            {isBalanced ? "Balanced" : "Unbalanced"}
          </div>
        </div>
      </div>

      {Boolean(journal.reversed_journal_id || journal.reversed_by_journal_id) && (
        <div className="rounded-md border border-amber-200 bg-amber-50 px-4 py-2.5 text-[13px] text-amber-900">
          {Boolean(journal.reversed_journal_id) && (
            <span>
              Reversal of{" "}
              <Link
                to={`/accounting/journals/${String(journal.reversed_journal_id)}`}
                className="font-mono underline"
              >
                {String(journal.reversed_journal_id)}
              </Link>
            </span>
          )}
          {Boolean(journal.reversed_by_journal_id) && (
            <span>
              Reversed by{" "}
              <Link
                to={`/accounting/journals/${String(journal.reversed_by_journal_id)}`}
                className="font-mono underline"
              >
                {String(journal.reversed_by_journal_id)}
              </Link>
            </span>
          )}
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">#</th>
              <th className="px-4 py-2.5">Account</th>
              <th className="px-4 py-2.5">Description</th>
              <th className="px-4 py-2.5 text-right">Functional Debit</th>
              <th className="px-4 py-2.5 text-right">Functional Credit</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {lines.map((ln) => (
              <tr key={String(ln.id)}>
                <td className="px-4 py-2.5 font-mono text-[12px] text-[#64748B]">
                  {String(ln.line_number)}
                </td>
                <td className="px-4 py-2.5 font-medium text-[#0F172A]">
                  <span className="font-mono text-[12px] text-[#64748B] mr-2">
                    {String(ln.account_code ?? "")}
                  </span>
                  {String(ln.account_name ?? ln.account_id)}
                </td>
                <td className="px-4 py-2.5 text-[#475569]">{String(ln.description || "—")}</td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F172A]">
                  {Number(ln.functional_debit_paise) > 0
                    ? formatINR(Number(ln.functional_debit_paise))
                    : "—"}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F172A]">
                  {Number(ln.functional_credit_paise) > 0
                    ? formatINR(Number(ln.functional_credit_paise))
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
                {formatINR(Number(journal.total_functional_debit_paise ?? 0))}
              </td>
              <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                {formatINR(Number(journal.total_functional_credit_paise ?? 0))}
              </td>
            </tr>
          </tfoot>
        </table>
      </div>

      {showReverse && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
          <div className="w-full max-w-md rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-lg">
            <h2 className="text-[16px] font-semibold text-[#0F172A]">Reverse Posted Journal</h2>
            <p className="mt-1 text-[12px] text-[#64748B]">
              Creates a linked reversal journal with swapped debits and credits in an open period.
            </p>
            <div className="mt-4 space-y-3">
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Reversal Date</label>
                <input
                  type="date"
                  value={reversalDate}
                  onChange={(e) => setReversalDate(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
                />
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Open Period</label>
                <select
                  value={effectiveRevPeriod}
                  onChange={(e) => setReversalPeriodId(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
                >
                  {openPeriods.map((p) => (
                    <option key={String(p.id)} value={String(p.id)}>
                      {String(p.name)}
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Reason (optional)</label>
                <input
                  value={reversalReason}
                  onChange={(e) => setReversalReason(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
                />
              </div>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowReverse(false)}
                className="rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px] font-medium text-[#475569]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => reverseMut.mutate()}
                disabled={!effectiveRevPeriod || reverseMut.isPending}
                className="rounded-md bg-amber-700 px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
              >
                Confirm Reversal
              </button>
            </div>
          </div>
        </div>
      )}
      </div>
    </div>
  );
}
