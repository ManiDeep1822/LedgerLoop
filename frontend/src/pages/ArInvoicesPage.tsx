import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ArInvoicesPage() {
  const qc = useQueryClient();
  const [showNew, setShowNew] = useState(false);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({
    customer_id: "",
    invoice_number: "",
    invoice_date: "2026-04-05",
    due_date: "2026-05-05",
    description: "Enterprise SaaS Subscription",
    unit_price_paise: "1000000",
  });

  const { data, isLoading } = useQuery({
    queryKey: ["ar-invoices"],
    queryFn: ({ signal }) => api.listArInvoices(signal),
  });
  const { data: custData } = useQuery({
    queryKey: ["customers"],
    queryFn: ({ signal }) => api.listCustomers(undefined, "active", signal),
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.createArInvoice({
        customer_id: form.customer_id,
        invoice_number: form.invoice_number,
        invoice_date: form.invoice_date,
        due_date: form.due_date,
        items: [
          {
            line_ref: "10",
            description: form.description,
            qty: "1",
            unit_price_paise: Number(form.unit_price_paise || 0),
          },
        ],
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["ar-invoices"] });
      setShowNew(false);
      setErr("");
    },
    onError: (e: Error) => setErr(e.message),
  });

  const items = data?.items ?? [];
  const customers = custData?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Customer Invoices (AR)
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Draft, tax-validate, approve, and recognize revenue explicitly.
          </p>
        </div>
        <button
          onClick={() => setShowNew((v) => !v)}
          className="rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white"
        >
          {showNew ? "Close" : "New AR Invoice"}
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
              <option value="">Select customer...</option>
              {customers.map((c) => (
                <option key={String(c.id)} value={String(c.id)}>
                  {String(c.legal_name)}
                </option>
              ))}
            </select>
            <input
              placeholder="Invoice # (e.g. AR-2026-001)"
              value={form.invoice_number}
              onChange={(e) => setForm({ ...form, invoice_number: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              type="number"
              placeholder="Amount (paise)"
              value={form.unit_price_paise}
              onChange={(e) => setForm({ ...form, unit_price_paise: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
          </div>
          <button
            onClick={() => createMut.mutate()}
            disabled={createMut.isPending}
            className="rounded-md bg-[#0F172A] px-3 py-1.5 text-[13px] font-medium text-white"
          >
            Create Draft Invoice
          </button>
        </div>
      )}

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Invoice #</th>
              <th className="px-3 py-2.5">Customer</th>
              <th className="px-3 py-2.5">Date</th>
              <th className="px-3 py-2.5 text-right">Total</th>
              <th className="px-3 py-2.5">Tax</th>
              <th className="px-3 py-2.5">Approval</th>
              <th className="px-3 py-2.5">Revenue</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <tr>
                <td colSpan={7} className="px-3 py-6 text-center text-[#64748B]">
                  Loading invoices...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-3 py-6 text-center text-[#64748B]">
                  No AR invoices found.
                </td>
              </tr>
            ) : (
              items.map((inv) => (
                <tr key={String(inv.id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-3 py-2.5 font-mono text-[12px]">
                    <Link to={`/ar/invoices/${inv.id}`} className="text-[#2563EB] hover:underline">
                      {String(inv.invoice_number)}
                    </Link>
                  </td>
                  <td className="px-3 py-2.5">{String(inv.customer_name)}</td>
                  <td className="px-3 py-2.5">{String(inv.invoice_date)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums font-medium">
                    {formatINR(Number(inv.total_paise))}
                  </td>
                  <td className="px-3 py-2.5">{String(inv.tax_status)}</td>
                  <td className="px-3 py-2.5">{String(inv.approval_status)}</td>
                  <td className="px-3 py-2.5">{String(inv.revenue_status)}</td>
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
