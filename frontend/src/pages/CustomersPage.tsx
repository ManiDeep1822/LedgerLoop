import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function CustomersPage() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [showNew, setShowNew] = useState(false);
  const [form, setForm] = useState({
    customer_code: "",
    legal_name: "",
    gstin: "",
    pan: "",
    contact_email: "",
    credit_limit_paise: "500000",
  });
  const [err, setErr] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["customers", q, statusFilter],
    queryFn: ({ signal }) => api.listCustomers(q || undefined, statusFilter || undefined, signal),
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.createCustomer({
        ...form,
        credit_limit_paise: Number(form.credit_limit_paise || 0),
        gstin: form.gstin || undefined,
        pan: form.pan || undefined,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["customers"] });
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
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">Customers</h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Tenant-isolated customer directory with GSTIN/PAN validation and credit limits.
          </p>
        </div>
        <button
          onClick={() => setShowNew((v) => !v)}
          className="rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[#1D4ED8]"
        >
          {showNew ? "Close" : "New Customer"}
        </button>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {showNew && (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
          {err && <div className="text-[12px] text-[#B91C1C]">{err}</div>}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <input
              placeholder="Code (e.g. CUST-01)"
              value={form.customer_code}
              onChange={(e) => setForm({ ...form, customer_code: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              placeholder="Legal Name"
              value={form.legal_name}
              onChange={(e) => setForm({ ...form, legal_name: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              placeholder="GSTIN (optional)"
              value={form.gstin}
              onChange={(e) => setForm({ ...form, gstin: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              placeholder="PAN (optional)"
              value={form.pan}
              onChange={(e) => setForm({ ...form, pan: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              placeholder="Contact Email"
              value={form.contact_email}
              onChange={(e) => setForm({ ...form, contact_email: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
            <input
              placeholder="Credit Limit (paise)"
              type="number"
              value={form.credit_limit_paise}
              onChange={(e) => setForm({ ...form, credit_limit_paise: e.target.value })}
              className="rounded border border-[#CBD5E1] px-2.5 py-1.5 text-[13px]"
            />
          </div>
          <button
            onClick={() => createMut.mutate()}
            disabled={createMut.isPending}
            className="rounded-md bg-[#0F172A] px-3 py-1.5 text-[13px] font-medium text-white"
          >
            Save Customer
          </button>
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        <input
          placeholder="Search code or name..."
          value={q}
          onChange={(e) => setQ(e.target.value)}
          className="rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 text-[13px] w-64"
        />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 text-[13px]"
        >
          <option value="">All statuses</option>
          <option value="active">Active</option>
          <option value="archived">Archived</option>
        </select>
      </div>

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Code</th>
              <th className="px-3 py-2.5">Legal Name</th>
              <th className="px-3 py-2.5">GSTIN</th>
              <th className="px-3 py-2.5">PAN</th>
              <th className="px-3 py-2.5 text-right">Credit Limit</th>
              <th className="px-3 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  Loading customers...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  No customers found.
                </td>
              </tr>
            ) : (
              items.map((c) => (
                <tr key={String(c.id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-3 py-2.5 font-mono text-[12px]">
                    <Link to={`/customers/${c.id}`} className="text-[#2563EB] hover:underline">
                      {String(c.customer_code)}
                    </Link>
                  </td>
                  <td className="px-3 py-2.5 font-medium text-[#0F172A]">
                    {String(c.legal_name)}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[12px] text-[#475569]">
                    {String(c.gstin ?? "—")}
                  </td>
                  <td className="px-3 py-2.5 font-mono text-[12px] text-[#475569]">
                    {String(c.pan_masked ?? "—")}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {formatINR(Number(c.credit_limit_paise ?? 0))}
                  </td>
                  <td className="px-3 py-2.5">
                    <span className="rounded px-2 py-0.5 text-[11px] font-medium bg-[#F1F5F9] text-[#334155]">
                      {String(c.status)}
                    </span>
                  </td>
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
