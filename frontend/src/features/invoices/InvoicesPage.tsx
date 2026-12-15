import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function InvoicesPage() {
  const queryClient = useQueryClient();
  const [q, setQ] = useState("");
  const [showForm, setShowForm] = useState(false);

  const [vendorId, setVendorId] = useState("");
  const [poId, setPoId] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [qty, setQty] = useState("100");
  const [unitPriceInr, setUnitPriceInr] = useState("1000");
  const [taxInr, setTaxInr] = useState("18000");
  const [noteType, setNoteType] = useState("standard");

  const { data: vendorsData } = useQuery({
    queryKey: ["vendors", "active"],
    queryFn: ({ signal }) => api.listVendors({ status: "active" }, signal),
  });
  const { data: posData } = useQuery({
    queryKey: ["purchase-orders", ""],
    queryFn: ({ signal }) => api.listPurchaseOrders({}, signal),
  });
  const { data, isLoading } = useQuery({
    queryKey: ["invoices", q],
    queryFn: ({ signal }) => api.listInvoices({ q }, signal),
  });

  const createMutation = useMutation({
    mutationFn: () => {
      const now = new Date();
      const due = new Date(now.getTime() + 30 * 86400 * 1000);
      return api.createManualInvoice({
        vendor_id: vendorId || String(vendorsData?.items?.[0]?.id ?? ""),
        po_id: poId || null,
        invoice_number: invoiceNumber.trim(),
        invoice_date: now.toISOString(),
        due_date: due.toISOString(),
        note_type: noteType,
        items: [
          {
            line_ref: "10",
            description: "Invoice line item",
            qty: Number.parseInt(qty, 10) || 1,
            unit_price_paise: Math.round(Number.parseFloat(unitPriceInr || "0") * 100),
            tax_paise: Math.round(Number.parseFloat(taxInr || "0") * 100),
          },
        ],
      });
    },
    onSuccess: (res) => {
      toast.success(
        res.exception_case_id
          ? `Invoice created; 3-way match opened ${String(res.exception_case_id)}`
          : "Invoice created and matched cleanly"
      );
      setShowForm(false);
      setInvoiceNumber("");
      queryClient.invalidateQueries({ queryKey: ["invoices"] });
      queryClient.invalidateQueries({ queryKey: ["exceptions"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const vendors = vendorsData?.items ?? [];
  const pos = posData?.items ?? [];
  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-4 lg:h-full lg:min-h-0">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Invoices</h1>
          <p className="text-sm text-[#475569]">
            Verified accounts payable invoices linked to documents, POs, and three-way matching
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/inbox/documents"
            className="inline-flex h-9 items-center rounded-md border border-[#E2E8F0] bg-white px-3 text-[13px] font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
          >
            Upload PDF / OCR / CSV
          </Link>
          <button
            type="button"
            onClick={() => setShowForm((v) => !v)}
            className="h-9 rounded-md bg-[#0F766E] px-3.5 text-[13px] font-medium text-white hover:bg-[#115E59]"
          >
            {showForm ? "Close form" : "New manual invoice"}
          </button>
        </div>
      </div>

      {showForm && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="grid shrink-0 grid-cols-1 gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px] md:grid-cols-6"
        >
          <div>
            <label className="block text-xs font-medium text-[#475569]">Vendor</label>
            <select
              value={vendorId || String(vendors[0]?.id ?? "")}
              onChange={(e) => setVendorId(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5"
            >
              {vendors.map((v) => (
                <option key={String(v.id)} value={String(v.id)}>
                  {String(v.name)}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">PO (optional)</label>
            <select
              value={poId}
              onChange={(e) => setPoId(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5"
            >
              <option value="">No PO</option>
              {pos.map((p) => (
                <option key={String(p.id)} value={String(p.id)}>
                  {String(p.po_number)}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Invoice No.</label>
            <input
              type="text"
              required
              value={invoiceNumber}
              onChange={(e) => setInvoiceNumber(e.target.value)}
              placeholder="INV-2026-001"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Type</label>
            <select
              value={noteType}
              onChange={(e) => setNoteType(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5"
            >
              <option value="standard">Standard</option>
              <option value="credit_note">Credit Note</option>
              <option value="debit_note">Debit Note</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Qty / Unit / Tax INR</label>
            <div className="mt-1 flex gap-1.5">
              <input
                type="number"
                min={1}
                value={qty}
                onChange={(e) => setQty(e.target.value)}
                className="h-9 w-16 rounded-md border border-[#E2E8F0] px-2 tabular-nums"
              />
              <input
                type="number"
                min={1}
                value={unitPriceInr}
                onChange={(e) => setUnitPriceInr(e.target.value)}
                className="h-9 w-20 rounded-md border border-[#E2E8F0] px-2 tabular-nums"
              />
              <input
                type="number"
                min={0}
                value={taxInr}
                onChange={(e) => setTaxInr(e.target.value)}
                className="h-9 flex-1 rounded-md border border-[#E2E8F0] px-2 tabular-nums"
              />
            </div>
          </div>
          <div className="flex items-end">
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="h-9 w-full rounded-md bg-[#0F766E] px-4 font-medium text-white hover:bg-[#115E59]"
            >
              Create &amp; Match
            </button>
          </div>
        </form>
      )}

      <div className="flex shrink-0 items-center gap-2">
        <input
          type="search"
          aria-label="Search invoices"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search invoice number or vendor..."
          className="h-9 w-72 rounded-md border border-[#E2E8F0] bg-white px-3 text-[13px]"
        />
      </div>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        {isLoading ? (
          <div className="h-40 animate-pulse bg-[#F1F5F9]" />
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#64748B]">No invoices recorded yet.</div>
        ) : (
          <div className="min-h-0 flex-1 overflow-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead className="sticky top-0 z-10 bg-[#F8FAFC] shadow-[inset_0_-1px_0_#E2E8F0]">
                <tr className="text-xs font-medium text-[#64748B]">
                  <th className="px-4 py-2.5">Invoice No.</th>
                  <th className="px-4 py-2.5">Vendor</th>
                  <th className="px-4 py-2.5">Source</th>
                  <th className="px-4 py-2.5 text-right">Total</th>
                  <th className="px-4 py-2.5">Match / Exception</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {items.map((inv) => (
                  <tr key={String(inv.id)} className="h-12 hover:bg-[#F8FAFC]">
                    <td className="px-4 py-2 font-mono text-xs">
                      <Link
                        to={`/invoices/${inv.id}`}
                        className="font-medium text-[#0F766E] hover:underline"
                      >
                        {String(inv.invoice_number)}
                      </Link>
                    </td>
                    <td className="px-4 py-2 font-medium text-[#0F172A]">
                      {String(inv.vendor_name || inv.vendor_id)}
                    </td>
                    <td className="px-4 py-2 text-xs uppercase text-[#64748B]">
                      {String(inv.source_type)}
                    </td>
                    <td className="px-4 py-2 text-right font-medium tabular-nums text-[#0F172A]">
                      {formatINR(Number(inv.total_paise ?? 0))}
                    </td>
                    <td className="px-4 py-2">
                      {inv.exception_case_id ? (
                        <Link
                          to={`/exceptions/${inv.exception_case_id}`}
                          className="text-xs font-medium text-[#B45309] hover:underline"
                        >
                          {String(inv.exception_case_id)}
                        </Link>
                      ) : (
                        <StatusBadge value="resolved" label="Matched clean" />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
