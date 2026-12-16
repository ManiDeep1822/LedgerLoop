import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ReconciliationDetailPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["recon-match", id],
    queryFn: ({ signal }) => api.getReconMatch(id, signal),
    enabled: Boolean(id),
  });

  const confirmMut = useMutation({
    mutationFn: () => api.confirmReconMatch(id, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["recon-match", id] }),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading match...</div>;
  const match = (data?.match ?? {}) as Record<string, unknown>;
  const allocs = (data?.allocations ?? []) as Array<Record<string, unknown>>;
  const precedents = (data?.precedents ?? []) as Array<Record<string, unknown>>;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold text-[#0F172A]">
            Reconciliation Match {String(match.id ?? "")}
          </h1>
          <p className="text-[12px] text-[#64748B]">
            Category: {String(match.match_category)} · Status: {String(match.status)} · Journal:{" "}
            {String(match.journal_id ?? "None (no duplicate journal)")}
          </p>
        </div>
        {match.status === "suggested" && (
          <button
            onClick={() => confirmMut.mutate()}
            className="rounded bg-[#2563EB] px-3 py-1.5 text-[13px] text-white"
          >
            Confirm Match
          </button>
        )}
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-2">
        <div className="text-[13px] font-semibold text-[#0F172A]">Evidence &amp; Allocations</div>
        <p className="text-[13px] text-[#475569]">{String(match.explanation ?? "")}</p>
        {allocs.map((a) => (
          <div key={String(a.id)} className="text-[12px] font-mono text-[#334155]">
            Line {String(a.statement_line_id)} ↔ {String(a.target_type)}:{String(a.target_id)} (
            {formatINR(Number(a.allocated_paise))})
          </div>
        ))}
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-2">
        <div className="text-[13px] font-semibold text-[#0F172A]">
          Hindsight Institutional Precedents (Advisory)
        </div>
        {precedents.length === 0 ? (
          <div className="text-[12px] text-[#64748B]">No historical precedents recalled.</div>
        ) : (
          precedents.map((p) => (
            <div key={String(p.memory_id)} className="rounded bg-[#F8FAFC] p-2.5 text-[12px]">
              <div className="font-mono text-[11px] text-[#64748B]">
                Memory {String(p.memory_id)}
              </div>
              <div className="mt-0.5 text-[#0F172A]">{String(p.content)}</div>
            </div>
          ))
        )}
      </div>
      </div>
    </div>
  );
}
