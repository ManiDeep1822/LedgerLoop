import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function TaxItcPage() {
  const qc = useQueryClient();
  const [filter, setFilter] = useState("");
  const { data } = useQuery({
    queryKey: ["tax", "itc", filter],
    queryFn: ({ signal }) => api.listItc(filter || undefined, signal),
  });
  const updateMut = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      api.updateItc(id, { eligibility_status: status }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["tax", "itc"] }),
  });

  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Input Tax Credit (ITC) Register
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Track eligible, Sec 17(5) blocked, reversed, and GSTR-2B matched credits.
          </p>
        </div>
        <select
          aria-label="Filter ITC status"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[13px]"
        >
          <option value="">All statuses</option>
          <option value="potentially_eligible">Potentially Eligible</option>
          <option value="eligible">Eligible</option>
          <option value="blocked_17_5">Blocked u/s 17(5)</option>
          <option value="reversed">Reversed</option>
        </select>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Invoice</th>
              <th className="px-4 py-2.5">Vendor</th>
              <th className="px-4 py-2.5">Eligibility</th>
              <th className="px-4 py-2.5">GSTR-2B</th>
              <th className="px-4 py-2.5 text-right">Eligible</th>
              <th className="px-4 py-2.5 text-right">Ineligible</th>
              <th className="px-4 py-2.5 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {items.map((row) => (
              <tr key={String(row.id)} className="hover:bg-[#F8FAFC]">
                <td className="px-4 py-2.5 font-mono text-[12px]">{String(row.invoice_number)}</td>
                <td className="px-4 py-2.5">{String(row.vendor_name)}</td>
                <td className="px-4 py-2.5">{String(row.eligibility_status)}</td>
                <td className="px-4 py-2.5">{String(row.gstr2b_status)}</td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F766E]">
                  {formatINR(Number(row.eligible_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#64748B]">
                  {formatINR(Number(row.ineligible_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right space-x-2">
                  {row.eligibility_status === "potentially_eligible" && (
                    <button
                      type="button"
                      onClick={() => updateMut.mutate({ id: String(row.id), status: "eligible" })}
                      className="text-[12px] font-medium text-[#0F766E] hover:underline"
                    >
                      Approve ITC
                    </button>
                  )}
                  {row.eligibility_status === "eligible" && (
                    <button
                      type="button"
                      onClick={() => updateMut.mutate({ id: String(row.id), status: "reversed" })}
                      className="text-[12px] font-medium text-amber-700 hover:underline"
                    >
                      Reverse
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </div>
    </div>
  );
}
