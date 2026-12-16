import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function PayablesPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["payables"],
    queryFn: ({ signal }) => api.listPayables(undefined, signal),
  });
  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Accounts Payable Subledger
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Posted vendor liabilities reconciled against GL Account 2100.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/payables/aging"
            className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
          >
            AP Aging
          </Link>
          <Link
            to="/payments/new"
            className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white"
          >
            New Payment Batch
          </Link>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        {isLoading ? (
          <div className="p-6 text-[13px] text-[#64748B]">Loading payables...</div>
        ) : items.length === 0 ? (
          <div className="p-6 text-center text-[13px] text-[#64748B]">
            No posted payables yet. Approve an invoice and post it to GL to create a vendor liability.
          </div>
        ) : (
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              <tr>
                <th className="px-4 py-2.5">Payable</th>
                <th className="px-4 py-2.5">Invoice</th>
                <th className="px-4 py-2.5">Vendor</th>
                <th className="px-4 py-2.5 text-right">Posted</th>
                <th className="px-4 py-2.5 text-right">Reserved</th>
                <th className="px-4 py-2.5 text-right">Settled</th>
                <th className="px-4 py-2.5 text-right">Outstanding</th>
                <th className="px-4 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {items.map((p) => (
                <tr key={String(p.id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-4 py-2.5 font-mono text-[12px] font-medium text-[#0F766E]">
                    <Link to={`/payables/${String(p.id)}`} className="hover:underline">
                      {String(p.id)}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[12px]">{String(p.invoice_number)}</td>
                  <td className="px-4 py-2.5">
                    <Link
                      to={`/vendors/${String(p.vendor_id)}/statement`}
                      className="text-[#0F766E] hover:underline"
                    >
                      {String(p.vendor_name)}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                    {formatINR(Number(p.posted_liability_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-amber-700">
                    {formatINR(Number(p.reserved_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums text-emerald-700">
                    {formatINR(Number(p.settled_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums font-semibold">
                    {formatINR(Number(p.outstanding_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5">{String(p.status)}</td>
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
