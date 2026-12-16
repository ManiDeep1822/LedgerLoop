import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function BankStatementsPage() {
  const qc = useQueryClient();
  const [bankId, setBankId] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [err, setErr] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["bank-statements"],
    queryFn: ({ signal }) => api.listBankStatements(signal),
  });
  const { data: acctsData } = useQuery({
    queryKey: ["bank-accounts"],
    queryFn: ({ signal }) => api.listBankAccounts(signal),
  });

  const importMut = useMutation({
    mutationFn: () => {
      const fd = new FormData();
      fd.append("bank_account_id", bankId);
      if (file) fd.append("file", file);
      return api.importBankStatement(fd);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["bank-statements"] });
      setErr("");
      setFile(null);
    },
    onError: (e: Error) => setErr(e.message),
  });

  const items = data?.items ?? [];
  const accts = acctsData?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">Bank Statements</h1>
        <p className="mt-0.5 text-[13px] text-[#64748B]">
          Import CSV bank statements with continuity validation, duplicate detection, and quarantine.
        </p>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
        {err && <div className="text-[12px] text-[#B91C1C]">{err}</div>}
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={bankId}
            onChange={(e) => setBankId(e.target.value)}
            className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
          >
            <option value="">Select bank account...</option>
            {accts.map((a) => (
              <option key={String(a.id)} value={String(a.id)}>
                {String(a.account_code)} ({String(a.bank_name)})
              </option>
            ))}
          </select>
          <input
            type="file"
            accept=".csv,text/csv"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            className="text-[13px]"
          />
          <button
            onClick={() => importMut.mutate()}
            disabled={!bankId || !file || importMut.isPending}
            className="rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
          >
            Import CSV Statement
          </button>
        </div>
      </div>

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Statement</th>
              <th className="px-3 py-2.5">Period</th>
              <th className="px-3 py-2.5 text-right">Lines</th>
              <th className="px-3 py-2.5 text-right">Closing Balance</th>
              <th className="px-3 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <tr>
                <td colSpan={5} className="px-3 py-6 text-center text-[#64748B]">
                  Loading statements...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={5} className="px-3 py-6 text-center text-[#64748B]">
                  No bank statements imported yet.
                </td>
              </tr>
            ) : (
              items.map((s) => (
                <tr key={String(s.id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-3 py-2.5 font-mono text-[12px]">
                    <Link
                      to={`/banking/statements/${s.id}`}
                      className="text-[#2563EB] hover:underline"
                    >
                      {String(s.filename)}
                    </Link>
                  </td>
                  <td className="px-3 py-2.5">
                    {String(s.period_start)} → {String(s.period_end)}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">{String(s.line_count)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {formatINR(Number(s.closing_balance_paise))}
                  </td>
                  <td className="px-3 py-2.5">{String(s.status)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      </div>
    </div>
  );
}
