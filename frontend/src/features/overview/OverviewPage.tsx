import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/services/api";
import { formatDateTime, formatINR, formatLabel } from "@/lib/format";

export function OverviewPage() {
  const navigate = useNavigate();
  const { data, isLoading, isError, refetch } = useQuery({
    queryKey: ["overview"],
    queryFn: ({ signal }) => api.getOverview(signal),
  });

  if (isLoading) {
    return <div className="h-48 animate-pulse rounded-lg bg-[#E2E8F0]" />;
  }
  if (isError || !data) {
    return (
      <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] p-4 text-sm text-[#B91C1C]">
        Failed to load workspace overview.{" "}
        <button type="button" onClick={() => refetch()} className="underline">
          Retry
        </button>
      </div>
    );
  }

  const { kpis } = data;

  return (
    <div className="flex flex-col gap-6 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Overview</h1>
        <p className="text-sm text-[#475569]">
          Operational accounts payable exceptions and Hindsight sync summary
        </p>
      </div>

      <div className="grid shrink-0 gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <button
          type="button"
          onClick={() => navigate("/exceptions?status=open")}
          className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-left hover:border-[#0F766E]"
        >
          <div className="text-xs text-[#64748B]">Open exceptions</div>
          <div className="mt-1 text-2xl font-semibold text-[#0F172A] tabular-nums">
            {kpis.open_exceptions}
          </div>
        </button>
        <button
          type="button"
          onClick={() => navigate("/exceptions")}
          className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-left hover:border-[#0F766E]"
        >
          <div className="text-xs text-[#64748B]">Amount under review</div>
          <div className="mt-1 text-2xl font-semibold text-[#0F172A] tabular-nums">
            {formatINR(kpis.total_under_review_paise)}
          </div>
        </button>
        <button
          type="button"
          onClick={() => navigate("/exceptions?severity=high")}
          className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-left hover:border-[#0F766E]"
        >
          <div className="text-xs text-[#64748B]">Urgent cases</div>
          <div className="mt-1 text-2xl font-semibold text-[#B91C1C] tabular-nums">
            {kpis.urgent_cases}
          </div>
        </button>
        <button
          type="button"
          onClick={() => navigate("/exceptions?status=resolved")}
          className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-left hover:border-[#0F766E]"
        >
          <div className="text-xs text-[#64748B]">Resolved cases</div>
          <div className="mt-1 text-2xl font-semibold text-[#166534] tabular-nums">
            {kpis.resolved_cases}
          </div>
        </button>
        <button
          type="button"
          onClick={() => navigate("/memory")}
          className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-left hover:border-[#0F766E]"
        >
          <div className="text-xs text-[#64748B]">Pending memory sync</div>
          <div className="mt-1 text-2xl font-semibold text-[#92400E] tabular-nums">
            {kpis.pending_memory_sync}
          </div>
        </button>
      </div>

      <div className="grid min-h-0 flex-1 gap-6 lg:grid-cols-2">
        <section className="flex min-h-0 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
          <h2 className="shrink-0 border-b border-[#E2E8F0] px-4 py-3 text-sm font-semibold text-[#0F172A]">
            Exceptions by category
          </h2>
          <ul className="min-h-0 flex-1 divide-y divide-[#E2E8F0] overflow-y-auto px-4 py-1 text-[13px]">
            {data.category_breakdown.map((c) => (
              <li key={c.type} className="flex items-center justify-between py-2.5">
                <button
                  type="button"
                  onClick={() => navigate(`/exceptions?primary_type=${c.type}`)}
                  className="text-[#0F172A] hover:text-[#0F766E]"
                >
                  {formatLabel(c.type)}
                </button>
                <span className="font-medium text-[#475569] tabular-nums">{c.count}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="flex min-h-0 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
          <h2 className="shrink-0 border-b border-[#E2E8F0] px-4 py-3 text-sm font-semibold text-[#0F172A]">
            Recent audit activity
          </h2>
          <ul className="min-h-0 flex-1 divide-y divide-[#E2E8F0] overflow-y-auto px-4 py-1 text-xs">
            {data.recent_activity.map((ev) => (
              <li key={ev.id} className="flex items-center justify-between py-2.5">
                <div>
                  <button
                    type="button"
                    onClick={() => navigate(`/exceptions/${ev.case_id}`)}
                    className="font-medium text-[#0F766E] hover:underline"
                  >
                    {ev.case_id}
                  </button>
                  <span className="ml-2 text-[#475569]">{formatLabel(ev.event_type)}</span>
                </div>
                <span className="text-[#64748B] tabular-nums">
                  {formatDateTime(ev.created_at)}
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
