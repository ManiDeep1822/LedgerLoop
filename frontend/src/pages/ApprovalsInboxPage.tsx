import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ApprovalsInboxPage() {
  const [statusFilter, setStatusFilter] = useState("");
  const { data, isLoading } = useQuery({
    queryKey: ["approvals", statusFilter],
    queryFn: ({ signal }) => api.listApprovals(statusFilter || undefined, signal),
  });

  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Approvals Inbox
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Sequential maker-checker invoice approvals pinned to immutable workflow versions.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            aria-label="Filter approval status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[13px]"
          >
            <option value="">All statuses</option>
            <option value="pending">Pending</option>
            <option value="approved">Approved</option>
            <option value="rejected">Rejected</option>
            <option value="invalidated">Invalidated</option>
          </select>
          <Link
            to="/settings/approval-workflows"
            className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
          >
            Workflow Policies
          </Link>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        {isLoading ? (
          <div className="p-6 text-[13px] text-[#64748B]">Loading approvals...</div>
        ) : items.length === 0 ? (
          <div className="p-6 text-center text-[13px] text-[#64748B]">
            No approval instances submitted yet.
          </div>
        ) : (
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              <tr>
                <th className="px-4 py-2.5">Instance</th>
                <th className="px-4 py-2.5">Invoice</th>
                <th className="px-4 py-2.5">Vendor</th>
                <th className="px-4 py-2.5 text-right">Amount</th>
                <th className="px-4 py-2.5">Step</th>
                <th className="px-4 py-2.5">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {items.map((row) => (
                <tr key={String(row.id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-4 py-2.5 font-mono text-[12px] font-medium text-[#0F766E]">
                    <Link to={`/approvals/${String(row.id)}`} className="hover:underline">
                      {String(row.id)}
                    </Link>
                  </td>
                  <td className="px-4 py-2.5 font-mono text-[12px]">{String(row.invoice_number)}</td>
                  <td className="px-4 py-2.5">{String(row.vendor_name)}</td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                    {formatINR(Number(row.total_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5 tabular-nums">Step {String(row.current_step_order)}</td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                        row.status === "approved"
                          ? "bg-emerald-50 text-emerald-700"
                          : row.status === "rejected" || row.status === "invalidated"
                            ? "bg-red-50 text-red-700"
                            : "bg-amber-50 text-amber-700"
                      }`}
                    >
                      {String(row.status)}
                    </span>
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
