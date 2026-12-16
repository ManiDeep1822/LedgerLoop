import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ArReceiptsPage() {
  const qc = useQueryClient();
  const [showNew, setShowNew] = useState(false);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({
    customer_id: "",
    receipt_number: "",
    receipt_date: "2026-04-10",
    amount_paise: "500000",
    period_id: "",
    utr_reference: "",
    receivable_id: "",
  });

  const { data, isLoading } = useQuery({
    queryKey: ["ar-receipts"],
    queryFn: ({ signal }) => api.listReceipts(signal),
  });
  const { data: custData } = useQuery({
    queryKey: ["customers"],
    queryFn: ({ signal }) => api.listCustomers(undefined, "active", signal),
  });
  const { data: recData } = useQuery({
    queryKey: ["ar-receivables"],
    queryFn: ({ signal }) => api.listReceivables(signal),
  });
  const { data: periodsData } = useQuery({
    queryKey: ["accounting-periods"],
    queryFn: ({ signal }) => api.listPeriods("open", signal),
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.createReceipt({
        customer_id: form.customer_id,
        receipt_number: form.receipt_number,
        receipt_date: form.receipt_date,
        amount_paise: Number(form.amount_paise || 0),
        period_id: form.period_id,
        utr_reference: form.utr_reference,
        allocations: form.receivable_id
          ? [{ receivable_id: form.receivable_id, allocated_paise: Number(form.amount_paise || 0) }]
          : [],
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["ar-receipts"] });
      qc.invalidateQueries({ queryKey: ["ar-receivables"] });
      setShowNew(false);
      setErr("");
    },
    onError: (e: Error) => setErr(e.message),
  });

  const items = data?.items ?? [];
  const customers = custData?.items ?? [];
  const receivables = (recData?.items ?? []).filter((r) => Number(r.outstanding_paise ?? 0) > 0);
  const periods = (periodsData?.items ?? []) as Array<Record<string, unknown>>;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Customer Receipts &amp; Unapplied Cash
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Unapplied credits: {formatINR(Number(data?.unapplied_credits_paise ?? 0))}
          </p>
        </div>
        <button
          onClick={() => setShowNew((v) => !v)}
          className="rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white"
        >
          {showNew ? "Close" : "Record Receipt"}
        </button>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {showNew && (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
          {err && <div className="text-[12px] text-[#B91C1C]">{err}</div>}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <select
              value={form.customer_id}
              onChange={(e) => setForm({ ...form, customer_id: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            >
              <option value="">Customer...</option>
              {customers.map((c) => (
                <option key={String(c.id)} value={String(c.id)}>
                  {String(c.legal_name)}
                </option>
              ))}
            </select>
            <input
              placeholder="Receipt # (e.g. RCPT-001)"
              value={form.receipt_number}
              onChange={(e) => setForm({ ...form, receipt_number: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              type="number"
              placeholder="Amount (paise)"
              value={form.amount_paise}
              onChange={(e) => setForm({ ...form, amount_paise: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <select
              value={form.period_id}
              onChange={(e) => setForm({ ...form, period_id: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            >
              <option value="">Period...</option>
              {periods.map((p) => (
                <option key={String(p.id)} value={String(p.id)}>
                  {String(p.name)}
                </option>
              ))}
            </select>
            <input
              placeholder="UTR Reference"
              value={form.utr_reference}
              onChange={(e) => setForm({ ...form, utr_reference: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <select
              value={form.receivable_id}
              onChange={(e) => setForm({ ...form, receivable_id: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            >
              <option value="">Advance / Unapplied Cash</option>
              {receivables.map((r) => (
                <option key={String(r.id)} value={String(r.id)}>
                  {String(r.invoice_number)} ({formatINR(Number(r.outstanding_paise))})
                </option>
              ))}
            </select>
          </div>
          <button
            onClick={() => createMut.mutate()}
            className="rounded-md bg-[#0F172A] px-3 py-1.5 text-[13px] font-medium text-white"
          >
            Post Receipt
          </button>
        </div>
      )}

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Receipt #</th>
              <th className="px-3 py-2.5">Customer</th>
              <th className="px-3 py-2.5">Date</th>
              <th className="px-3 py-2.5">UTR</th>
              <th className="px-3 py-2.5 text-right">Amount</th>
              <th className="px-3 py-2.5 text-right">Allocated</th>
              <th className="px-3 py-2.5 text-right">Unallocated</th>
              <th className="px-3 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <tr>
                <td colSpan={8} className="px-3 py-6 text-center text-[#64748B]">
                  Loading receipts...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={8} className="px-3 py-6 text-center text-[#64748B]">
                  No receipts recorded yet.
                </td>
              </tr>
            ) : (
              items.map((r) => (
                <tr key={String(r.id)}>
                  <td className="px-3 py-2.5 font-mono text-[12px]">{String(r.receipt_number)}</td>
                  <td className="px-3 py-2.5">{String(r.customer_name)}</td>
                  <td className="px-3 py-2.5">{String(r.receipt_date)}</td>
                  <td className="px-3 py-2.5 font-mono text-[12px]">
                    {String(r.utr_reference || "—")}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {formatINR(Number(r.amount_paise))}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {formatINR(Number(r.allocated_paise))}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {formatINR(Number(r.unallocated_paise))}
                  </td>
                  <td className="px-3 py-2.5">{String(r.status)}</td>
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
