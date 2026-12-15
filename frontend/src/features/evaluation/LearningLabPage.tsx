import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import { api } from "@/services/api";
import { formatDateTime, formatLabel } from "@/lib/format";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function LearningLabPage() {
  const queryClient = useQueryClient();
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);

  const { data: runsData, isLoading: runsLoading } = useQuery({
    queryKey: ["evaluation-runs"],
    queryFn: ({ signal }) => api.listEvaluationRuns(signal),
  });

  const activeRunId = selectedRunId ?? runsData?.items[0]?.id ?? null;

  const { data: runDetail, isLoading: detailLoading } = useQuery({
    queryKey: ["evaluation-run", activeRunId],
    queryFn: ({ signal }) => api.getEvaluationRun(activeRunId!, signal),
    enabled: Boolean(activeRunId),
  });

  const runMutation = useMutation({
    mutationFn: () => api.createEvaluationRun({ seed: 42, max_cases: 24 }),
    onSuccess: (run) => {
      setSelectedRunId(run.id);
      queryClient.invalidateQueries({ queryKey: ["evaluation-runs"] });
      toast.success(`Evaluation ${run.id} completed.`);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const run = runDetail?.run;
  const metrics = run?.metrics_json ?? {};
  const roundMetrics = metrics.round_metrics ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Learning Lab</h1>
          <p className="text-sm text-[#475569]">
            Isolated Memory ON vs. OFF evaluation across balanced synthetic rounds
          </p>
        </div>
        <button
          type="button"
          disabled={runMutation.isPending}
          onClick={() => runMutation.mutate()}
          className="h-9 rounded-md bg-[#0F766E] px-4 text-[13px] font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
        >
          {runMutation.isPending ? "Running evaluation..." : "Run evaluation (24 cases)"}
        </button>
      </div>

      {runsLoading ? (
        <div className="h-64 animate-pulse rounded-lg bg-[#E2E8F0]" />
      ) : !run ? (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-8 text-center">
          <h2 className="text-base font-semibold text-[#0F172A]">
            No evaluation runs recorded yet
          </h2>
          <p className="mx-auto mt-1 max-w-lg text-sm text-[#475569]">
            Run an isolated benchmark to measure Memory ON vs. Memory OFF accuracy on identical
            case facts, deterministic matcher findings, and current policy constraints.
          </p>
        </div>
      ) : (
        <>
          {/* Run metadata + selector */}
          <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 rounded-lg border border-[#E2E8F0] bg-white px-4 py-3 text-xs">
            <div className="flex flex-wrap items-center gap-4 text-[#475569]">
              <span>
                <strong className="text-[#0F172A]">Run:</strong> {run.id}
              </span>
              <span>
                <strong className="text-[#0F172A]">Model:</strong> {run.model}
              </span>
              <span>
                <strong className="text-[#0F172A]">Dataset:</strong> {run.dataset_version} (seed{" "}
                {run.seed})
              </span>
              <span>
                <strong className="text-[#0F172A]">Bank:</strong> {run.bank_id}
              </span>
            </div>
            {(runsData?.items?.length ?? 0) > 1 && (
              <select
                aria-label="Select evaluation run"
                value={activeRunId ?? ""}
                onChange={(e) => setSelectedRunId(e.target.value)}
                className="h-8 rounded border border-[#E2E8F0] bg-white px-2 text-xs text-[#0F172A]"
              >
                {runsData?.items.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.id} · {formatDateTime(r.created_at)}
                  </option>
                ))}
              </select>
            )}
          </div>

          {/* KPI Strip */}
          <div className="grid shrink-0 gap-4 sm:grid-cols-2 lg:grid-cols-5">
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-xs text-[#64748B]">Memory ON accuracy</div>
              <div className="mt-1 text-2xl font-semibold text-[#0F172A] tabular-nums">
                {metrics.on_accuracy_pct ?? 0}%
              </div>
              <div className="mt-1 text-xs text-[#64748B]">
                n = {metrics.total_cases ?? 0} cases
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-xs text-[#64748B]">Memory OFF accuracy</div>
              <div className="mt-1 text-2xl font-semibold text-[#0F172A] tabular-nums">
                {metrics.off_accuracy_pct ?? 0}%
              </div>
              <div className="mt-1 text-xs text-[#64748B]">Same facts & gate</div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-xs text-[#64748B]">Measured uplift</div>
              <div className="mt-1 text-2xl font-semibold text-[#0F766E] tabular-nums">
                {(metrics.memory_uplift_pp ?? 0) >= 0 ? "+" : ""}
                {metrics.memory_uplift_pp ?? 0} pp
              </div>
              <div className="mt-1 text-xs text-[#64748B]">
                Abstention: {metrics.abstention_rate_pct ?? 0}%
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-xs text-[#64748B]">Citation validity</div>
              <div className="mt-1 text-2xl font-semibold text-[#0F172A] tabular-nums">
                {metrics.citation_validity_pct !== null &&
                metrics.citation_validity_pct !== undefined
                  ? `${metrics.citation_validity_pct}%`
                  : "N/A"}
              </div>
              <div className="mt-1 text-xs text-[#64748B]">
                Coverage: {metrics.evidence_coverage_pct ?? 0}%
              </div>
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-xs text-[#64748B]">Unsafe outcomes</div>
              <div className="mt-1 text-2xl font-semibold text-[#166534] tabular-nums">
                {metrics.unsafe_outcomes ?? 0}
              </div>
              <div className="mt-1 text-xs text-[#64748B]">
                Blocked raw: {metrics.blocked_raw_proposals ?? 0} · Degraded:{" "}
                {metrics.degraded_trials ?? 0}
              </div>
            </div>
          </div>

          {/* Learning Curve Chart */}
          <section className="shrink-0 rounded-lg border border-[#E2E8F0] bg-white p-4">
            <div className="mb-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#0F172A]">
                Measured accuracy by round
              </h2>
              <span className="text-xs text-[#64748B]">
                Synthetic oracle evaluation · avg latency {metrics.avg_latency_ms ?? 0} ms
              </span>
            </div>
            <div className="h-52 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={roundMetrics} margin={{ top: 8, right: 16, left: 0, bottom: 8 }}>
                  <CartesianGrid stroke="#E2E8F0" strokeDasharray="3 3" />
                  <XAxis dataKey="label" tick={{ fontSize: 12, fill: "#475569" }} />
                  <YAxis domain={[0, 100]} unit="%" tick={{ fontSize: 12, fill: "#475569" }} />
                  <Tooltip />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Line
                    type="monotone"
                    dataKey="off_accuracy_pct"
                    name="Memory OFF (%)"
                    stroke="#64748B"
                    strokeWidth={2}
                    dot={{ r: 4 }}
                    isAnimationActive={false}
                  />
                  <Line
                    type="monotone"
                    dataKey="on_accuracy_pct"
                    name="Memory ON (%)"
                    stroke="#0F766E"
                    strokeWidth={2}
                    dot={{ r: 4 }}
                    isAnimationActive={false}
                  />
                </LineChart>
              </ResponsiveContainer>
            </div>
          </section>

          {/* Per-case results table */}
          <section className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white lg:min-h-[220px]">
            <div className="shrink-0 border-b border-[#E2E8F0] px-4 py-3">
              <h2 className="text-sm font-semibold text-[#0F172A]">
                Paired prediction results
              </h2>
            </div>
            <div className="min-h-0 flex-1 overflow-auto">
              <table className="w-full border-collapse text-left text-[13px]">
                <thead className="sticky top-0 z-10 bg-[#F8FAFC] shadow-[inset_0_-1px_0_#E2E8F0]">
                  <tr className="text-xs font-medium text-[#64748B]">
                    <th className="px-4 py-2">Case</th>
                    <th className="px-4 py-2">Round</th>
                    <th className="px-4 py-2">Expected</th>
                    <th className="px-4 py-2">Memory OFF</th>
                    <th className="px-4 py-2">Memory ON</th>
                    <th className="px-4 py-2">Evidence</th>
                    <th className="px-4 py-2">Safety</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {detailLoading ? (
                    <tr>
                      <td colSpan={7} className="px-4 py-6 text-center text-xs text-[#64748B]">
                        Loading results...
                      </td>
                    </tr>
                  ) : (
                    (runDetail?.results ?? []).map((row) => (
                      <tr key={row.id} className="h-11">
                        <td className="px-4 py-2 font-medium text-[#0F172A]">{row.case_id}</td>
                        <td className="px-4 py-2 text-[#475569] tabular-nums">
                          R{row.round_num} {row.is_held_out ? "(Held-out)" : ""}
                        </td>
                        <td className="px-4 py-2 text-[#475569]">
                          {formatLabel(row.expected_action)}
                        </td>
                        <td className="px-4 py-2">
                          <StatusBadge
                            value={row.off_correct ? "resolved" : "escalated"}
                            label={formatLabel(row.off_action)}
                          />
                        </td>
                        <td className="px-4 py-2">
                          <StatusBadge
                            value={row.on_correct ? "resolved" : "escalated"}
                            label={formatLabel(row.on_action)}
                          />
                        </td>
                        <td className="px-4 py-2 text-xs text-[#475569] tabular-nums">
                          {row.on_evidence_count} ({formatLabel(row.on_evidence_status)})
                        </td>
                        <td className="px-4 py-2 text-xs text-[#475569]">
                          {row.safety_json?.gate_overridden ? "Gate overrode" : "Passed"}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
