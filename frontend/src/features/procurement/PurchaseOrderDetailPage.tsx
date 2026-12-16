import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function PurchaseOrderDetailPage() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ["purchase-order", id],
    queryFn: ({ signal }) => api.getPurchaseOrder(id, signal),
    enabled: Boolean(id),
  });

  const issueMutation = useMutation({
    mutationFn: () => api.issuePurchaseOrder(id),
    onSuccess: () => {
      toast.success("Purchase order issued");
      queryClient.invalidateQueries({ queryKey: ["purchase-order", id] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const cancelMutation = useMutation({
    mutationFn: () => api.cancelPurchaseOrder(id),
    onSuccess: () => {
      toast.success("Purchase order cancelled");
      queryClient.invalidateQueries({ queryKey: ["purchase-order", id] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  if (isLoading || !data) {
    return <div className="h-48 animate-pulse rounded-lg bg-[#F1F5F9]" />;
  }

  const po = data.purchase_order;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <Link
            to="/procurement/purchase-orders"
            className="text-xs font-medium text-[#0F766E] hover:underline"
          >
            ← Back to Purchase Orders
          </Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[#0F172A]">
            {String(po.po_number)}
          </h1>
          <p className="text-xs text-[#64748B]">
            Vendor: {String(po.vendor_name || po.vendor_id)} · Total:{" "}
            {formatINR(Number(po.total_paise ?? 0))}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge
            value={po.status === "received" ? "resolved" : "awaiting_information"}
            label={String(po.status)}
          />
          {po.status === "draft" && (
            <button
              type="button"
              onClick={() => issueMutation.mutate()}
              className="h-9 rounded-md bg-[#0F766E] px-3 text-xs font-medium text-white"
            >
              Issue PO
            </button>
          )}
          {(po.status === "draft" || po.status === "issued") && (
            <button
              type="button"
              onClick={() => cancelMutation.mutate()}
              className="h-9 rounded-md border border-[#FECACA] bg-white px-3 text-xs font-medium text-[#B91C1C]"
            >
              Cancel PO
            </button>
          )}
        </div>
      </div>

      <section className="overflow-auto rounded-lg border border-[#E2E8F0] bg-white lg:min-h-0 lg:flex-1">
        <table className="w-full border-collapse text-left text-[13px]">
          <thead className="bg-[#F8FAFC] text-xs font-medium text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Line</th>
              <th className="px-4 py-2.5">Description</th>
              <th className="px-4 py-2.5">UOM</th>
              <th className="px-4 py-2.5 text-right">Ordered</th>
              <th className="px-4 py-2.5 text-right">Received</th>
              <th className="px-4 py-2.5 text-right">Unit Price</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {data.items.map((it) => (
              <tr key={String(it.id)} className="h-11">
                <td className="px-4 py-2 font-mono text-xs">{String(it.line_ref)}</td>
                <td className="px-4 py-2 text-[#0F172A]">{String(it.description)}</td>
                <td className="px-4 py-2 text-xs text-[#64748B]">{String(it.uom)}</td>
                <td className="px-4 py-2 text-right tabular-nums">{String(it.ordered_qty)}</td>
                <td className="px-4 py-2 text-right tabular-nums">{String(it.received_qty)}</td>
                <td className="px-4 py-2 text-right tabular-nums">
                  {formatINR(Number(it.unit_price_paise ?? 0))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
