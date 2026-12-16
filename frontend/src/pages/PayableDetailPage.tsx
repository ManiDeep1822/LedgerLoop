import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function PayableDetailPage() {
  const { id = "" } = useParams();
  const { data, isLoading } = useQuery({
    queryKey: ["payable", id],
    queryFn: ({ signal }) => api.getPayableDetail(id, signal),
    enabled: Boolean(id),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading payable...</div>;
  if (!data) return <div className="p-6 text-[13px] text-red-600">Payable not found.</div>;

  const p = data.payable as Record<string, unknown>;
  const allocs = (data.allocations as Array<Record<string, unknown>>) ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex items-center justify-between">
        <div>
          <h1 className="font-mono text-[20px] font-semibold text-[#0F172A]">
            {String(p.id)} · {String(p.invoice_number)}
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Vendor: {String(p.vendor_name)} · Due {String(p.due_date)}
          </p>
        </div>
        <Link
          to="/payables"
          className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium"
        >
          Back to Payables
        </Link>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Posted Liability</div>
          <div className="mt-1 text-[16px] font-semibold tabular-nums">
            {formatINR(Number(p.posted_liability_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Reserved</div>
          <div className="mt-1 text-[16px] font-semibold tabular-nums text-amber-700">
            {formatINR(Number(p.reserved_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Settled</div>
          <div className="mt-1 text-[16px] font-semibold tabular-nums text-emerald-700">
            {formatINR(Number(p.settled_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Outstanding</div>
          <div className="mt-1 text-[16px] font-semibold tabular-nums text-[#0F766E]">
            {formatINR(Number(p.outstanding_paise ?? 0))}
          </div>
        </div>
      </div>

      {Boolean(p.posted_journal_id) && (
        <div className="rounded-md border border-[#E2E8F0] bg-white px-4 py-2.5 text-[13px]">
          Posted Journal:{" "}
          <Link
            to={`/accounting/journals/${String(p.posted_journal_id)}`}
            className="font-mono text-[#0F766E] underline"
          >
            {String(p.posted_journal_id)}
          </Link>
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <div className="border-b border-[#E2E8F0] px-4 py-3 text-[13px] font-semibold">
          Payment Allocations ({allocs.length})
        </div>
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Allocation ID</th>
              <th className="px-4 py-2.5">Payment Item</th>
              <th className="px-4 py-2.5 text-right">Amount</th>
              <th className="px-4 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {allocs.map((a) => (
              <tr key={String(a.id)}>
                <td className="px-4 py-2.5 font-mono text-[12px]">{String(a.id)}</td>
                <td className="px-4 py-2.5 font-mono text-[12px]">{String(a.payment_item_id)}</td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(a.amount_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5">{String(a.status)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </div>
    </div>
  );
}
