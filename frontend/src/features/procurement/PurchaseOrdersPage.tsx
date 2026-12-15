import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function PurchaseOrdersPage() {
  const queryClient = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [showForm, setShowForm] = useState(false);

  const [vendorId, setVendorId] = useState("");
  const [poNumber, setPoNumber] = useState("");
  const [desc, setDesc] = useState("Logistics freight service");
  const [qty, setQty] = useState("100");
  const [unitPriceInr, setUnitPriceInr] = useState("1000");

  const { data: vendorsData } = useQuery({
    queryKey: ["vendors", "active"],
    queryFn: ({ signal }) => api.listVendors({ status: "active" }, signal),
  });

  const { data, isLoading } = useQuery({
    queryKey: ["purchase-orders", statusFilter],
    queryFn: ({ signal }) => api.listPurchaseOrders({ status: statusFilter }, signal),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createPurchaseOrder({
        vendor_id: vendorId || String(vendorsData?.items?.[0]?.id ?? ""),
        po_number: poNumber.trim() || undefined,
        status: "issued",
        items: [
          {
            line_ref: "10",
            description: desc.trim(),
            uom: "EA",
            ordered_qty: Number.parseInt(qty, 10) || 1,
            unit_price_paise: Math.round(Number.parseFloat(unitPriceInr || "0") * 100),
            tax_bps: 1800,
          },
        ],
      }),
    onSuccess: () => {
      toast.success("Purchase order created");
      setShowForm(false);
      setPoNumber("");
      queryClient.invalidateQueries({ queryKey: ["purchase-orders"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const vendors = vendorsData?.items ?? [];
  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-4 lg:h-full lg:min-h-0">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Purchase Orders</h1>
          <p className="text-sm text-[#475569]">
            Issued procurement commitments with line-item tolerances and receipt tracking
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowForm((v) => !v)}
          className="h-9 rounded-md bg-[#0F766E] px-3.5 text-[13px] font-medium text-white hover:bg-[#115E59]"
        >
          {showForm ? "Close form" : "New purchase order"}
        </button>
      </div>

      {showForm && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="grid shrink-0 grid-cols-1 gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px] md:grid-cols-5"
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
            <label className="block text-xs font-medium text-[#475569]">PO Number</label>
            <input
              type="text"
              value={poNumber}
              onChange={(e) => setPoNumber(e.target.value)}
              placeholder="Auto-generated if blank"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Line Description</label>
            <input
              type="text"
              required
              value={desc}
              onChange={(e) => setDesc(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Qty / Unit INR</label>
            <div className="mt-1 flex gap-2">
              <input
                type="number"
                min={1}
                value={qty}
                onChange={(e) => setQty(e.target.value)}
                className="h-9 w-20 rounded-md border border-[#E2E8F0] px-2 tabular-nums"
              />
              <input
                type="number"
                min={1}
                value={unitPriceInr}
                onChange={(e) => setUnitPriceInr(e.target.value)}
                className="h-9 flex-1 rounded-md border border-[#E2E8F0] px-2 tabular-nums"
              />
            </div>
          </div>
          <div className="flex items-end">
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="h-9 w-full rounded-md bg-[#0F766E] px-4 font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
            >
              Issue PO
            </button>
          </div>
        </form>
      )}

      <div className="flex shrink-0 items-center gap-2">
        <select
          aria-label="Filter PO status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="h-9 rounded-md border border-[#E2E8F0] bg-white px-2.5 text-[13px]"
        >
          <option value="">All statuses</option>
          <option value="draft">Draft</option>
          <option value="issued">Issued</option>
          <option value="partially_received">Partially received</option>
          <option value="received">Received</option>
          <option value="cancelled">Cancelled</option>
        </select>
      </div>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        {isLoading ? (
          <div className="h-40 animate-pulse bg-[#F1F5F9]" />
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#64748B]">No purchase orders found.</div>
        ) : (
          <div className="min-h-0 flex-1 overflow-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead className="sticky top-0 z-10 bg-[#F8FAFC] shadow-[inset_0_-1px_0_#E2E8F0]">
                <tr className="text-xs font-medium text-[#64748B]">
                  <th className="px-4 py-2.5">PO Number</th>
                  <th className="px-4 py-2.5">Vendor</th>
                  <th className="px-4 py-2.5 text-right">Tax</th>
                  <th className="px-4 py-2.5 text-right">Total</th>
                  <th className="px-4 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {items.map((po) => (
                  <tr key={String(po.id)} className="h-12 hover:bg-[#F8FAFC]">
                    <td className="px-4 py-2 font-mono text-xs">
                      <Link
                        to={`/procurement/purchase-orders/${po.id}`}
                        className="font-medium text-[#0F766E] hover:underline"
                      >
                        {String(po.po_number)}
                      </Link>
                    </td>
                    <td className="px-4 py-2 font-medium text-[#0F172A]">
                      {String(po.vendor_name || po.vendor_id)}
                    </td>
                    <td className="px-4 py-2 text-right tabular-nums text-[#475569]">
                      {formatINR(Number(po.tax_paise ?? 0))}
                    </td>
                    <td className="px-4 py-2 text-right font-medium tabular-nums text-[#0F172A]">
                      {formatINR(Number(po.total_paise ?? 0))}
                    </td>
                    <td className="px-4 py-2">
                      <StatusBadge
                        value={po.status === "received" ? "resolved" : "awaiting_information"}
                        label={String(po.status)}
                      />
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
