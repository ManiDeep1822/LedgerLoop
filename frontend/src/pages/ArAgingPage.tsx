import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ArAgingPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["ar-aging"],
    queryFn: ({ signal }) => api.getArAging(signal),
  });

  const buckets = (data?.buckets ?? {}) as Record<string, number>;
  const items = (data?.items ?? []) as Array<Record<string, unknown>>;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
          Accounts Receivable Aging
        </h1>
        <p className="mt-0.5 text-[13px] text-[#64748B]">
          As of {String(data?.as_of ?? "today")} · Total Outstanding{" "}
          {formatINR(Number(data?.total_outstanding_paise ?? 0))}
        </p>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {[
          ["Current", buckets.current ?? 0],
          ["1–30 Days", buckets["1_30"] ?? 0],
          ["31–60 Days", buckets["31_60"] ?? 0],
          ["61–90 Days", buckets["61_90"] ?? 0],
          ["90+ Days", buckets["90_plus"] ?? 0],
        ].map(([label, val]) => (
          <div key={String(label)} className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
            <div className="text-[11px] uppercase text-[#64748B]">{label}</div>
            <div className="mt-1 text-[16px] font-semibold tabular-nums">
              {formatINR(Number(val))}
            </div>
          </div>
        ))}
      </div>

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Receivable</th>
              <th className="px-3 py-2.5">Customer</th>
              <th className="px-3 py-2.5">Due Date</th>
              <th className="px-3 py-2.5 text-right">Days Overdue</th>
              <th className="px-3 py-2.5">Bucket</th>
              <th className="px-3 py-2.5 text-right">Outstanding</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  Loading aging schedule...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  No open receivables.
                </td>
              </tr>
            ) : (
              items.map((it) => (
                <tr key={String(it.receivable_id)}>
                  <td className="px-3 py-2.5 font-mono text-[12px]">{String(it.receivable_id)}</td>
                  <td className="px-3 py-2.5">{String(it.customer_name)}</td>
                  <td className="px-3 py-2.5">{String(it.due_date)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {String(it.days_overdue)}
                  </td>
                  <td className="px-3 py-2.5">{String(it.bucket)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums font-medium">
                    {formatINR(Number(it.outstanding_paise))}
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
