import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";

export function IntelligenceHubPage() {
  const { data } = useQuery({
    queryKey: ["intelligence-summary"],
    queryFn: ({ signal }) => api.getIntelligenceSummary(signal),
  });
  const { data: precData } = useQuery({
    queryKey: ["policy-precedence"],
    queryFn: ({ signal }) => api.getPolicyPrecedence("v1", signal),
  });

  const order = (precData?.precedence_order ?? []) as string[];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Hindsight Organizational Intelligence
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Tenant-isolated institutional memory, policy-aware precedence, and advisory AI tools.
          </p>
        </div>
        <div className="flex gap-2">
          <Link
            to="/intelligence/assistant"
            className="rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white"
          >
            Financial Assistant
          </Link>
          <Link
            to="/intelligence/anomalies"
            className="rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
          >
            Anomaly Review
          </Link>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Active Memory Events</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums">
            {String(data?.memory_events_active ?? 0)}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Hindsight Synchronized</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums">
            {String(data?.memory_events_synchronized ?? 0)}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Open Anomalies</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums">
            {String(data?.open_anomalies_count ?? 0)}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Assistant Queries</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums">
            {String(data?.assistant_queries_count ?? 0)}
          </div>
        </div>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-2">
        <div className="text-[13px] font-semibold text-[#0F172A]">
          Deterministic Decision Precedence Hierarchy
        </div>
        <ol className="list-decimal pl-5 text-[13px] text-[#334155] space-y-1">
          {order.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>
      </div>
      </div>
    </div>
  );
}
