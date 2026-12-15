import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatDateTime, formatLabel } from "@/lib/format";

export function ActivityPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["activity"],
    queryFn: ({ signal }) => api.listActivity(signal),
  });

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">
          Learning Activity
        </h1>
        <p className="text-sm text-[#475569]">
          Chronological audit trail of exception detection, proposals, human decisions, and
          Hindsight synchronization
        </p>
      </div>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        {isLoading ? (
          <div className="h-48 animate-pulse bg-[#F1F5F9]" />
        ) : (
          <div className="min-h-0 flex-1 overflow-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead className="sticky top-0 z-10 bg-[#F8FAFC] shadow-[inset_0_-1px_0_#E2E8F0]">
                <tr className="text-xs font-medium text-[#64748B]">
                  <th className="px-4 py-2.5">Timestamp</th>
                  <th className="px-4 py-2.5">Case</th>
                  <th className="px-4 py-2.5">Event</th>
                  <th className="px-4 py-2.5">Actor</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {(data?.items ?? []).map((ev) => (
                  <tr key={ev.id} className="h-11">
                    <td className="px-4 py-2 text-xs text-[#64748B] tabular-nums">
                      {formatDateTime(ev.created_at)}
                    </td>
                    <td className="px-4 py-2 font-medium">
                      <Link
                        to={`/exceptions/${ev.case_id}`}
                        className="text-[#0F766E] hover:underline"
                      >
                        {ev.case_id}
                      </Link>
                    </td>
                    <td className="px-4 py-2 text-[#0F172A]">{formatLabel(ev.event_type)}</td>
                    <td className="px-4 py-2 text-[#475569]">{ev.actor}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
