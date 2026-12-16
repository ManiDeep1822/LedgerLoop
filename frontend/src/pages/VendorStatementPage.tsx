import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function VendorStatementPage() {
  const { id = "" } = useParams();
  const { data, isLoading } = useQuery({
    queryKey: ["vendor-statement", id],
    queryFn: ({ signal }) => api.getVendorStatement(id, signal),
    enabled: Boolean(id),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading statement...</div>;
  if (!data) return <div className="p-6 text-[13px] text-red-600">Vendor not found.</div>;

  const vendor = data.vendor as Record<string, unknown>;
  const summary = data.summary as Record<string, number>;
  const payables = (data.payables as Array<Record<string, unknown>>) ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex items-center justify-between">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Vendor Statement · {String(vendor.name)}
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            GSTIN: {String(vendor.gstin || "—")} · Bank: {String(vendor.bank_account_masked || "—")}
          </p>
        </div>
        <Link
          to={`/vendors/${id}`}
          className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium"
        >
          Vendor Profile
        </Link>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Total Billed</div>
          <div className="mt-1 text-[16px] font-semibold tabular-nums">
            {formatINR(summary.total_posted_paise ?? 0)}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Settled</div>
          <div className="mt-1 text-[16px] font-semibold tabular-nums text-emerald-700">
            {formatINR(summary.total_settled_paise ?? 0)}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Reserved</div>
          <div className="mt-1 text-[16px] font-semibold tabular-nums text-amber-700">
            {formatINR(summary.total_reserved_paise ?? 0)}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Net Outstanding</div>
          <div className="mt-1 text-[16px] font-semibold tabular-nums text-[#0F766E]">
            {formatINR(summary.total_outstanding_paise ?? 0)}
          </div>
        </div>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Payable</th>
              <th className="px-4 py-2.5">Due Date</th>
              <th className="px-4 py-2.5 text-right">Posted</th>
              <th className="px-4 py-2.5 text-right">Settled</th>
              <th className="px-4 py-2.5 text-right">Outstanding</th>
              <th className="px-4 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {payables.map((p) => (
              <tr key={String(p.id)}>
                <td className="px-4 py-2.5 font-mono text-[12px]">{String(p.id)}</td>
                <td className="px-4 py-2.5 tabular-nums">{String(p.due_date)}</td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(p.posted_liability_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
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
      </div>
      </div>
    </div>
  );
}
