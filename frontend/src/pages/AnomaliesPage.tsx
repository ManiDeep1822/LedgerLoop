import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";

export function AnomaliesPage() {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["anomalies"],
    queryFn: ({ signal }) => api.listAnomalies(signal),
  });

  const scanMut = useMutation({
    mutationFn: () => api.scanAnomalies(),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["anomalies"] }),
  });
  const revMut = useMutation({
    mutationFn: (vars: { id: string; status: "reviewed" | "dismissed" }) =>
      api.reviewAnomaly(vars.id, vars.status),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["anomalies"] }),
  });

  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Proactive Anomaly Review
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Deterministic &amp; statistical review findings requiring human verification.
          </p>
        </div>
        <button
          onClick={() => scanMut.mutate()}
          disabled={scanMut.isPending}
          className="rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white"
        >
          {scanMut.isPending ? "Scanning..." : "Run Anomaly Scan"}
        </button>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Type</th>
              <th className="px-3 py-2.5">Severity</th>
              <th className="px-3 py-2.5">Entity</th>
              <th className="px-3 py-2.5">Explanation</th>
              <th className="px-3 py-2.5">Status</th>
              <th className="px-3 py-2.5 text-right">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  Loading anomalies...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  No anomalies detected.
                </td>
              </tr>
            ) : (
              items.map((a) => (
                <tr key={String(a.id)}>
                  <td className="px-3 py-2.5 font-mono text-[12px]">{String(a.finding_type)}</td>
                  <td className="px-3 py-2.5">{String(a.severity)}</td>
                  <td className="px-3 py-2.5 font-mono text-[12px]">
                    {String(a.entity_type)}:{String(a.entity_id)}
                  </td>
                  <td className="px-3 py-2.5 text-[12px] text-[#475569]">{String(a.explanation)}</td>
                  <td className="px-3 py-2.5">{String(a.status)}</td>
                  <td className="px-3 py-2.5 text-right space-x-2">
                    {a.status === "open" && (
                      <>
                        <button
                          onClick={() => revMut.mutate({ id: String(a.id), status: "reviewed" })}
                          className="rounded bg-[#0F172A] px-2.5 py-1 text-[11px] text-white"
                        >
                          Mark Reviewed
                        </button>
                        <button
                          onClick={() => revMut.mutate({ id: String(a.id), status: "dismissed" })}
                          className="rounded border border-[#CBD5E1] px-2.5 py-1 text-[11px]"
                        >
                          Dismiss
                        </button>
                      </>
                    )}
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      </div>
    </div>
  );
}
