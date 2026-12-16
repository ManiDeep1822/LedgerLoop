import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function BankAccountsPage() {
  const qc = useQueryClient();
  const [showNew, setShowNew] = useState(false);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({
    account_code: "",
    bank_name: "",
    account_number: "",
    ifsc_code: "",
    opening_balance_paise: "0",
  });

  const { data, isLoading } = useQuery({
    queryKey: ["bank-accounts"],
    queryFn: ({ signal }) => api.listBankAccounts(signal),
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.createBankAccount({
        ...form,
        opening_balance_paise: Number(form.opening_balance_paise || 0),
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["bank-accounts"] });
      setShowNew(false);
      setErr("");
    },
    onError: (e: Error) => setErr(e.message),
  });

  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">Bank Accounts</h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Organization-owned bank accounts with masked numbers and maker-checker change control.
          </p>
        </div>
        <button
          onClick={() => setShowNew((v) => !v)}
          className="rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white"
        >
          {showNew ? "Close" : "Add Bank Account"}
        </button>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {showNew && (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
          {err && <div className="text-[12px] text-[#B91C1C]">{err}</div>}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <input
              placeholder="Code (e.g. HDFC-OPS)"
              value={form.account_code}
              onChange={(e) => setForm({ ...form, account_code: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              placeholder="Bank Name"
              value={form.bank_name}
              onChange={(e) => setForm({ ...form, bank_name: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              placeholder="Account Number"
              value={form.account_number}
              onChange={(e) => setForm({ ...form, account_number: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              placeholder="IFSC (11 chars)"
              value={form.ifsc_code}
              onChange={(e) => setForm({ ...form, ifsc_code: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              type="number"
              placeholder="Opening Balance (paise)"
              value={form.opening_balance_paise}
              onChange={(e) => setForm({ ...form, opening_balance_paise: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
          </div>
          <button
            onClick={() => createMut.mutate()}
            className="rounded-md bg-[#0F172A] px-3 py-1.5 text-[13px] font-medium text-white"
          >
            Save Bank Account
          </button>
        </div>
      )}

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Code</th>
              <th className="px-3 py-2.5">Bank</th>
              <th className="px-3 py-2.5">Account #</th>
              <th className="px-3 py-2.5">IFSC</th>
              <th className="px-3 py-2.5 text-right">Opening Balance</th>
              <th className="px-3 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  Loading bank accounts...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  No bank accounts configured.
                </td>
              </tr>
            ) : (
              items.map((b) => (
                <tr key={String(b.id)}>
                  <td className="px-3 py-2.5 font-mono text-[12px]">{String(b.account_code)}</td>
                  <td className="px-3 py-2.5 font-medium">{String(b.bank_name)}</td>
                  <td className="px-3 py-2.5 font-mono text-[12px]">
                    {String(b.account_number_masked)}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[12px]">{String(b.ifsc_code)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {formatINR(Number(b.opening_balance_paise ?? 0))}
                  </td>
                  <td className="px-3 py-2.5">{String(b.status)}</td>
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
