import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function CustomerDetailPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["customer-statement", id],
    queryFn: ({ signal }) => api.getCustomerStatement(id, signal),
    enabled: Boolean(id),
  });
  const archiveMut = useMutation({
    mutationFn: () => api.archiveCustomer(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["customer-statement", id] }),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading customer...</div>;
  const cust = (data?.customer ?? {}) as Record<string, unknown>;
  const sum = (data?.summary ?? {}) as Record<string, unknown>;
  const recs = (data?.receivables ?? []) as Array<Record<string, unknown>>;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold text-[#0F172A]">
            {String(cust.legal_name ?? "Customer")}
          </h1>
          <p className="text-[12px] text-[#64748B]">
            Code {String(cust.customer_code ?? "")} · GSTIN {String(cust.gstin ?? "—")} · PAN{" "}
            {String(cust.pan_masked ?? "—")}
          </p>
        </div>
        {cust.status === "active" && (
          <button
            onClick={() => archiveMut.mutate()}
            className="rounded border border-[#CBD5E1] bg-white px-3 py-1.5 text-[13px] text-[#0F172A]"
          >
            Archive Customer
          </button>
        )}
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Total Invoiced</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(sum.total_invoiced_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Outstanding AR</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(sum.total_outstanding_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Unapplied Credits</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(sum.total_unapplied_credit_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Credit Utilization</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {String(sum.credit_utilization_pct ?? 0)}%
          </div>
        </div>
      </div>

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Invoice</th>
              <th className="px-3 py-2.5">Due Date</th>
              <th className="px-3 py-2.5 text-right">Posted</th>
              <th className="px-3 py-2.5 text-right">Receipts</th>
              <th className="px-3 py-2.5 text-right">Outstanding</th>
              <th className="px-3 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {recs.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  No receivables recorded yet.
                </td>
              </tr>
            ) : (
              recs.map((r) => (
                <tr key={String(r.id)}>
                  <td className="px-3 py-2 font-mono text-[12px]">{String(r.invoice_number)}</td>
                  <td className="px-3 py-2">{String(r.due_date)}</td>
                  <td className="px-3 py-2 text-right tabular-nums">
                    {formatINR(Number(r.posted_paise))}
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums">
                    {formatINR(Number(r.allocated_receipt_paise))}
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums font-medium">
                    {formatINR(Number(r.outstanding_paise))}
                  </td>
                  <td className="px-3 py-2">{String(r.status)}</td>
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
