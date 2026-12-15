import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Search } from "lucide-react";
import { api } from "@/services/api";
import { formatDateTime } from "@/lib/format";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function MemoryExplorerPage() {
  const [queryInput, setQueryInput] = useState("Sri Sai Traders rate variance");
  const [submittedQuery, setSubmittedQuery] = useState("Sri Sai Traders rate variance");

  const { data, isLoading } = useQuery({
    queryKey: ["memory-search", submittedQuery],
    queryFn: ({ signal }) => api.searchMemory(submittedQuery, signal),
    enabled: submittedQuery.trim().length >= 2,
  });

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    if (queryInput.trim().length >= 2) {
      setSubmittedQuery(queryInput.trim());
    }
  };

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Memory Explorer</h1>
        <p className="text-sm text-[#475569]">
          Live Hindsight Cloud recall results alongside local SQLite outbox sync records
        </p>
      </div>

      <form onSubmit={handleSearch} className="flex max-w-xl shrink-0 gap-2">
        <div className="relative flex-1">
          <Search className="pointer-events-none absolute top-2.5 left-2.5 h-4 w-4 text-[#64748B]" />
          <input
            type="search"
            value={queryInput}
            onChange={(e) => setQueryInput(e.target.value)}
            placeholder="Query Hindsight memory..."
            className="h-9 w-full rounded-md border border-[#E2E8F0] bg-white pr-3 pl-8 text-[13px]"
          />
        </div>
        <button
          type="submit"
          className="h-9 rounded-md bg-[#0F766E] px-4 text-[13px] font-medium text-white hover:bg-[#115E59]"
        >
          Recall
        </button>
      </form>

      <div className="flex min-h-0 flex-1 flex-col gap-5">
        {/* Section 1: Actual Hindsight Recall */}
        <section className="flex max-h-64 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white p-4 lg:max-h-[38%]">
          <div className="flex shrink-0 items-center justify-between">
            <h2 className="text-sm font-semibold text-[#0F172A]">Hindsight Cloud recall</h2>
            <StatusBadge
              value={data?.hindsight_degraded ? "failed" : "synchronized"}
              label={data?.hindsight_degraded ? "Degraded / unconfigured" : "Live recall"}
            />
          </div>

          {data?.hindsight_error && (
            <div className="mt-3 shrink-0 rounded border border-[#FDE68A] bg-[#FFFBEB] px-3 py-2 text-xs text-[#92400E]">
              {data.hindsight_error}
            </div>
          )}

          {isLoading ? (
            <div className="mt-3 h-24 animate-pulse rounded bg-[#F1F5F9]" />
          ) : (data?.hindsight_results ?? []).length === 0 ? (
            <p className="mt-3 text-xs text-[#64748B]">
              No Hindsight memories matched this query.
            </p>
          ) : (
            <ul className="mt-3 min-h-0 flex-1 divide-y divide-[#E2E8F0] overflow-y-auto text-xs">
              {data?.hindsight_results.map((item, idx) => (
                <li key={idx} className="py-2.5 pr-2">
                  <div className="font-medium text-[#0F172A]">
                    {String(item.source_case_id ?? "")} · ID: {String(item.memory_id ?? "")}
                  </div>
                  <p className="mt-0.5 text-[#475569]">{String(item.reason ?? "")}</p>
                </li>
              ))}
            </ul>
          )}
        </section>

        {/* Section 2: Local Outbox Records (explicitly separated) */}
        <section className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
          <div className="shrink-0 border-b border-[#E2E8F0] px-4 py-3">
            <h2 className="text-sm font-semibold text-[#0F172A]">
              Local outbox sync records (SQLite)
            </h2>
          </div>
          <div className="min-h-0 flex-1 overflow-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead className="sticky top-0 z-10 bg-[#F8FAFC] shadow-[inset_0_-1px_0_#E2E8F0]">
                <tr className="text-xs font-medium text-[#64748B]">
                  <th className="px-4 py-2">Operation</th>
                  <th className="px-4 py-2">Case</th>
                  <th className="px-4 py-2">Bank</th>
                  <th className="px-4 py-2">Status</th>
                  <th className="px-4 py-2">Updated</th>
                </tr>
              </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {(data?.local_operations ?? []).length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-xs text-[#64748B]">
                    No local memory sync operations recorded yet.
                  </td>
                </tr>
              ) : (
                (data?.local_operations ?? []).map((op) => (
                  <tr key={op.id} className="h-11">
                    <td className="px-4 py-2 font-medium text-[#0F172A]">{op.id}</td>
                    <td className="px-4 py-2">
                      <Link
                        to={`/exceptions/${op.case_id}`}
                        className="text-[#0F766E] hover:underline"
                      >
                        {op.case_id}
                      </Link>
                    </td>
                    <td className="px-4 py-2 text-[#475569]">{op.bank_id}</td>
                    <td className="px-4 py-2">
                      <StatusBadge value={op.status} />
                    </td>
                    <td className="px-4 py-2 text-xs text-[#64748B] tabular-nums">
                      {formatDateTime(op.updated_at)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
