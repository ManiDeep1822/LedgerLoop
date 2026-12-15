import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/services/api";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function GoodsReceiptsPage() {
  const queryClient = useQueryClient();
  const [poId, setPoId] = useState("");
  const [lineRef, setLineRef] = useState("10");
  const [receivedQty, setReceivedQty] = useState("50");
  const [deliveryRef, setDeliveryRef] = useState("");
  const [warehouse, setWarehouse] = useState("Main Warehouse");

  const { data: posData } = useQuery({
    queryKey: ["purchase-orders", ""],
    queryFn: ({ signal }) => api.listPurchaseOrders({}, signal),
  });

  const { data, isLoading } = useQuery({
    queryKey: ["goods-receipts"],
    queryFn: ({ signal }) => api.listGoodsReceipts("", signal),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createGoodsReceipt({
        po_id: poId || String(receivablePos[0]?.id ?? ""),
        delivery_ref: deliveryRef.trim(),
        warehouse_location: warehouse.trim(),
        items: [
          {
            line_ref: lineRef.trim(),
            received_qty: Number.parseInt(receivedQty, 10) || 1,
            rejected_qty: 0,
          },
        ],
      }),
    onSuccess: () => {
      toast.success("Goods receipt recorded");
      setDeliveryRef("");
      queryClient.invalidateQueries({ queryKey: ["goods-receipts"] });
      queryClient.invalidateQueries({ queryKey: ["purchase-orders"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const receivablePos = (posData?.items ?? []).filter(
    (p) => p.status === "issued" || p.status === "partially_received"
  );
  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-4 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Goods Receipts</h1>
        <p className="text-sm text-[#475569]">
          Record partial or full deliveries against issued purchase orders
        </p>
      </div>

      {receivablePos.length > 0 && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="grid shrink-0 grid-cols-1 gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px] md:grid-cols-5"
        >
          <div>
            <label className="block text-xs font-medium text-[#475569]">Purchase Order</label>
            <select
              value={poId || String(receivablePos[0]?.id ?? "")}
              onChange={(e) => setPoId(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5"
            >
              {receivablePos.map((p) => (
                <option key={String(p.id)} value={String(p.id)}>
                  {String(p.po_number)} ({String(p.status)})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Line Ref</label>
            <input
              type="text"
              required
              value={lineRef}
              onChange={(e) => setLineRef(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Received Qty</label>
            <input
              type="number"
              min={1}
              required
              value={receivedQty}
              onChange={(e) => setReceivedQty(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5 tabular-nums"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Warehouse / Ref</label>
            <input
              type="text"
              value={warehouse}
              onChange={(e) => setWarehouse(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div className="flex items-end">
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="h-9 w-full rounded-md bg-[#0F766E] px-4 font-medium text-white hover:bg-[#115E59]"
            >
              Record GRN
            </button>
          </div>
        </form>
      )}

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        {isLoading ? (
          <div className="h-40 animate-pulse bg-[#F1F5F9]" />
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#64748B]">No goods receipts recorded yet.</div>
        ) : (
          <div className="min-h-0 flex-1 overflow-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead className="sticky top-0 z-10 bg-[#F8FAFC] shadow-[inset_0_-1px_0_#E2E8F0]">
                <tr className="text-xs font-medium text-[#64748B]">
                  <th className="px-4 py-2.5">GRN Number</th>
                  <th className="px-4 py-2.5">PO ID</th>
                  <th className="px-4 py-2.5">Warehouse</th>
                  <th className="px-4 py-2.5">Status</th>
                  <th className="px-4 py-2.5">Accepted Date</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {items.map((g) => (
                  <tr key={String(g.id)} className="h-12">
                    <td className="px-4 py-2 font-mono text-xs font-medium text-[#0F172A]">
                      {String(g.grn_number)}
                    </td>
                    <td className="px-4 py-2 font-mono text-xs text-[#0F766E]">{String(g.po_id)}</td>
                    <td className="px-4 py-2 text-[#475569]">{String(g.warehouse_location)}</td>
                    <td className="px-4 py-2">
                      <StatusBadge value="resolved" label={String(g.verification_status)} />
                    </td>
                    <td className="px-4 py-2 text-xs text-[#64748B]">
                      {new Date(String(g.accepted_date)).toLocaleDateString()}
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
