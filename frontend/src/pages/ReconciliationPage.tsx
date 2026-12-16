import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ReconciliationPage() {
  const qc = useQueryClient();
  const [bankId, setBankId] = useState("");
  const [periodId, setPeriodId] = useState("");
  const [selectedLine, setSelectedLine] = useState<string>("");
  const [selectedTarget, setSelectedTarget] = useState<string>("");
  const [err, setErr] = useState("");

  const { data: acctsData } = useQuery({
    queryKey: ["bank-accounts"],
    queryFn: ({ signal }) => api.listBankAccounts(signal),
  });
  const { data: periodsData } = useQuery({
    queryKey: ["accounting-periods"],
    queryFn: ({ signal }) => api.listPeriods("open", signal),
  });
  const { data, isLoading } = useQuery({
    queryKey: ["recon-workspace", bankId],
    queryFn: ({ signal }) => api.listReconWorkspace(bankId || undefined, signal),
  });

  const runMut = useMutation({
    mutationFn: () => api.runReconMatching({ bank_account_id: bankId }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recon-workspace"] });
      setErr("");
    },
    onError: (e: Error) => setErr(e.message),
  });
  const confirmMut = useMutation({
    mutationFn: (matchId: string) =>
      api.confirmReconMatch(matchId, { period_id: periodId || undefined }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recon-workspace"] });
      setErr("");
    },
    onError: (e: Error) => setErr(e.message),
  });
  const rejectMut = useMutation({
    mutationFn: (matchId: string) =>
      api.rejectReconMatch(matchId, { reason: "Rejected in workspace" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["recon-workspace"] }),
  });

  const accts = acctsData?.items ?? [];
  const periods = (periodsData?.items ?? []) as Array<Record<string, unknown>>;
  const lines = (data?.lines ?? []) as Array<Record<string, unknown>>;
  const cands = (data?.candidates ?? {}) as Record<string, Array<Record<string, unknown>>>;
  const matches = (data?.matches ?? []) as Array<Record<string, unknown>>;

  const manualMut = useMutation({
    mutationFn: () => {
      const ln = lines.find((l) => String(l.id) === selectedLine);
      const [tType, tId] = selectedTarget.split(":");
      const amt = ln ? (Number(ln.credit_paise) || Number(ln.debit_paise)) - Number(ln.matched_paise || 0) : 0;
      return api.createManualMatch({
        bank_account_id: String(ln?.bank_account_id || bankId),
        match_type: tType === "bank_fee" ? "bank_adjustment" : "one_to_one",
        allocations: [
          {
            statement_line_id: selectedLine,
            target_type: tType,
            target_id: tId,
            allocated_paise: amt,
          },
        ],
      });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["recon-workspace"] });
      setSelectedLine("");
      setSelectedTarget("");
      setErr("");
    },
    onError: (e: Error) => setErr(e.message),
  });

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Bank Reconciliation Workspace
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Deterministic matching against AP payments &amp; AR receipts with duplicate-journal prevention.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <select
            value={bankId}
            onChange={(e) => setBankId(e.target.value)}
            className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-[13px]"
          >
            <option value="">All bank accounts</option>
            {accts.map((a) => (
              <option key={String(a.id)} value={String(a.id)}>
                {String(a.account_code)}
              </option>
            ))}
          </select>
          <select
            value={periodId}
            onChange={(e) => setPeriodId(e.target.value)}
            className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-[13px]"
          >
            <option value="">Period (for new postings)...</option>
            {periods.map((p) => (
              <option key={String(p.id)} value={String(p.id)}>
                {String(p.name)}
              </option>
            ))}
          </select>
          <button
            onClick={() => runMut.mutate()}
            disabled={!bankId || runMut.isPending}
            className="rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
          >
            Run Deterministic Match
          </button>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {err && <div className="rounded bg-[#FEF2F2] p-3 text-[12px] text-[#B91C1C]">{err}</div>}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
          <h2 className="text-[14px] font-semibold text-[#0F172A]">Bank Statement Lines</h2>
          <div className="max-h-80 overflow-y-auto divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <div className="py-4 text-[13px] text-[#64748B]">Loading lines...</div>
            ) : (
              lines.map((ln) => {
                const amt = Number(ln.credit_paise) || Number(ln.debit_paise);
                const rem = amt - Number(ln.matched_paise || 0);
                return (
                  <label
                    key={String(ln.id)}
                    className="flex items-start justify-between gap-2 py-2 text-[12px] cursor-pointer"
                  >
                    <div className="flex items-start gap-2">
                      <input
                        type="radio"
                        name="reconLine"
                        checked={selectedLine === String(ln.id)}
                        onChange={() => setSelectedLine(String(ln.id))}
                      />
                      <div>
                        <div className="font-medium text-[#0F172A]">{String(ln.description)}</div>
                        <div className="text-[#64748B]">
                          {String(ln.txn_date)} · UTR {String(ln.utr || "—")} ·{" "}
                          {String(ln.recon_status)}
                        </div>
                      </div>
                    </div>
                    <div className="text-right tabular-nums">
                      <div className="font-medium">
                        {Number(ln.credit_paise) > 0 ? "+" : "-"}
                        {formatINR(amt)}
                      </div>
                      <div className="text-[11px] text-[#64748B]">Rem {formatINR(rem)}</div>
                    </div>
                  </label>
                );
              })
            )}
          </div>
        </div>

        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
          <h2 className="text-[14px] font-semibold text-[#0F172A]">
            Candidate Financial Transactions
          </h2>
          <div className="max-h-72 overflow-y-auto divide-y divide-[#E2E8F0] text-[12px]">
            {(cands.customer_receipts ?? []).map((r) => (
              <label
                key={String(r.id)}
                className="flex items-center justify-between py-2 cursor-pointer"
              >
                <div className="flex items-center gap-2">
                  <input
                    type="radio"
                    name="reconTarget"
                    checked={selectedTarget === `customer_receipt:${r.id}`}
                    onChange={() => setSelectedTarget(`customer_receipt:${r.id}`)}
                  />
                  <span>
                    Receipt {String(r.receipt_number)} (UTR {String(r.utr_reference || "—")})
                  </span>
                </div>
                <span className="tabular-nums font-medium">{formatINR(Number(r.amount_paise))}</span>
              </label>
            ))}
            {(cands.payment_items ?? []).map((p) => (
              <label
                key={String(p.id)}
                className="flex items-center justify-between py-2 cursor-pointer"
              >
                <div className="flex items-center gap-2">
                  <input
                    type="radio"
                    name="reconTarget"
                    checked={selectedTarget === `payment_item:${p.id}`}
                    onChange={() => setSelectedTarget(`payment_item:${p.id}`)}
                  />
                  <span>
                    AP Payment {String(p.payment_reference)} ({String(p.status)})
                  </span>
                </div>
                <span className="tabular-nums font-medium">
                  {formatINR(Number(p.allocated_paise))}
                </span>
              </label>
            ))}
          </div>
          <button
            onClick={() => manualMut.mutate()}
            disabled={!selectedLine || !selectedTarget || manualMut.isPending}
            className="rounded-md bg-[#0F172A] px-3 py-1.5 text-[12px] font-medium text-white disabled:opacity-50"
          >
            Create Selected Match
          </button>
        </div>
      </div>

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Match</th>
              <th className="px-3 py-2.5">Category</th>
              <th className="px-3 py-2.5 text-right">Amount</th>
              <th className="px-3 py-2.5">Evidence / Explanation</th>
              <th className="px-3 py-2.5">Status</th>
              <th className="px-3 py-2.5 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {matches.map((m) => (
              <tr key={String(m.id)}>
                <td className="px-3 py-2.5 font-mono text-[12px]">
                  <Link to={`/reconciliation/${m.id}`} className="text-[#2563EB] hover:underline">
                    {String(m.id)}
                  </Link>
                </td>
                <td className="px-3 py-2.5 text-[12px]">{String(m.match_category)}</td>
                <td className="px-3 py-2.5 text-right tabular-nums">
                  {formatINR(Number(m.total_statement_paise))}
                </td>
                <td className="px-3 py-2.5 text-[12px] text-[#475569]">
                  {String(m.explanation)}
                </td>
                <td className="px-3 py-2.5">{String(m.status)}</td>
                <td className="px-3 py-2.5 text-right space-x-2">
                  {m.status === "suggested" && (
                    <>
                      <button
                        onClick={() => confirmMut.mutate(String(m.id))}
                        className="rounded bg-[#0F172A] px-2.5 py-1 text-[11px] text-white"
                      >
                        Confirm
                      </button>
                      <button
                        onClick={() => rejectMut.mutate(String(m.id))}
                        className="rounded border border-[#CBD5E1] px-2.5 py-1 text-[11px]"
                      >
                        Reject
                      </button>
                    </>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </div>
    </div>
  );
}
