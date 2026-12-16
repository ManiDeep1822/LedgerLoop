import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function PaymentsPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["payment-batches"],
    queryFn: ({ signal }) => api.listPaymentBatches(undefined, signal),
  });
  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Payment Batches
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Maker-checker payment authorization, generic CSV demo export, and UTR settlement verification.
          </p>
        </div>
        <Link
          to="/payments/new"
          className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[#0D9488]"
        >
          New Payment Batch
        </Link>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        {isLoading ? (
          <div className="p-6 text-[13px] text-[#64748B]">Loading payment batches...</div>
        ) : items.length === 0 ? (
          <div className="p-6 text-center text-[13px] text-[#64748B]">
            No payment batches created yet.
          </div>
        ) : (
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              <tr>
                <th className="px-4 py-2.5">Batch #</th>
                <th className="px-4 py-2.5">Currency</th>
                <th className="px-4 py-2.5 text-right">Total Amount</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Authorized</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {items.map((b) => (
                <tr key={String(b.id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-4 py-2.5 font-mono text-[12px] font-medium text-[#0F766E]">
                    <Link to={`/payments/${String(b.id)}`} className="hover:underline">
                      {String(b.batch_number)}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5">{String(b.currency)}</td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums font-semibold">
                    {formatINR(Number(b.total_amount_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5">
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">
                      {String(b.status)}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-[12px] text-[#64748B]">
                    {b.authorized_at ? "Yes" : "Pending"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
      </div>
    </div>
  );
}
