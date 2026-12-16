import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";

export function AccountingPeriodsPage() {
  const qc = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("FY 2026-27");
  const [startDate, setStartDate] = useState("2026-04-01");
  const [endDate, setEndDate] = useState("2027-03-31");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["accounting", "fiscal-years"],
    queryFn: ({ signal }) => api.listFiscalYears(signal),
  });

  const createFyMut = useMutation({
    mutationFn: () =>
      api.createFiscalYear({
        name,
        start_date: startDate,
        end_date: endDate,
        auto_generate_monthly: true,
      }),
    onSuccess: () => {
      setErrorMsg(null);
      setShowCreate(false);
      qc.invalidateQueries({ queryKey: ["accounting", "fiscal-years"] });
      qc.invalidateQueries({ queryKey: ["accounting", "periods"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const actionMut = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "close" | "reopen" | "lock" }) => {
      if (action === "close") return api.closePeriod(id, "Period close");
      if (action === "reopen") return api.reopenPeriod(id, "Controlled reopen");
      return api.lockPeriod(id, "Final audit lock");
    },
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["accounting", "fiscal-years"] });
      qc.invalidateQueries({ queryKey: ["accounting", "periods"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const fiscalYears = data?.fiscal_years ?? [];
  const periods = data?.periods ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Fiscal Years &amp; Accounting Periods
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Control posting windows. Closed and locked periods reject all journal postings.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowCreate(true)}
          className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[#0D9488]"
        >
          New Fiscal Year
        </button>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}

      {fiscalYears.length > 0 && (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {fiscalYears.map((fy) => (
            <div key={String(fy.id)} className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="flex items-center justify-between">
                <span className="text-[14px] font-semibold text-[#0F172A]">{String(fy.name)}</span>
                <span className="rounded bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
                  {String(fy.status)}
                </span>
              </div>
              <div className="mt-1 text-[12px] text-[#64748B] tabular-nums">
                {String(fy.start_date)} to {String(fy.end_date)}
              </div>
            </div>
          ))}
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        {isLoading ? (
          <div className="p-6 text-[13px] text-[#64748B]">Loading periods...</div>
        ) : periods.length === 0 ? (
          <div className="p-6 text-center text-[13px] text-[#64748B]">
            No accounting periods configured yet. Create a fiscal year to generate monthly periods.
          </div>
        ) : (
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              <tr>
                <th className="px-4 py-2.5">#</th>
                <th className="px-4 py-2.5">Period</th>
                <th className="px-4 py-2.5">Start Date</th>
                <th className="px-4 py-2.5">End Date</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5 text-right">Controls</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {periods.map((p) => (
                <tr key={String(p.id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-4 py-2.5 font-mono text-[12px] text-[#64748B] tabular-nums">
                    {String(p.period_number)}
                  </td>
                  <td className="px-4 py-2.5 font-medium text-[#0F172A]">{String(p.name)}</td>
                  <td className="px-4 py-2.5 text-[#475569] tabular-nums">{String(p.start_date)}</td>
                  <td className="px-4 py-2.5 text-[#475569] tabular-nums">{String(p.end_date)}</td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`inline-flex rounded px-2 py-0.5 text-[11px] font-medium ${
                        p.status === "open"
                          ? "bg-emerald-50 text-emerald-700"
                          : p.status === "closed"
                            ? "bg-amber-50 text-amber-700"
                            : "bg-slate-200 text-slate-700"
                      }`}
                    >
                      {String(p.status)}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 text-right space-x-2">
                    {p.status === "open" && (
                      <button
                        type="button"
                        onClick={() => actionMut.mutate({ id: String(p.id), action: "close" })}
                        className="text-[12px] font-medium text-amber-700 hover:underline"
                      >
                        Close
                      </button>
                    )}
                    {p.status === "closed" && (
                      <>
                        <button
                          type="button"
                          onClick={() => actionMut.mutate({ id: String(p.id), action: "reopen" })}
                          className="text-[12px] font-medium text-[#0F766E] hover:underline"
                        >
                          Reopen
                        </button>
                        <button
                          type="button"
                          onClick={() => actionMut.mutate({ id: String(p.id), action: "lock" })}
                          className="text-[12px] font-medium text-slate-700 hover:underline"
                        >
                          Lock
                        </button>
                      </>
                    )}
                    {p.status === "locked" && (
                      <span className="text-[11px] text-[#64748B]">Locked</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
          <div className="w-full max-w-md rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-lg">
            <h2 className="text-[16px] font-semibold text-[#0F172A]">Create Fiscal Year</h2>
            <div className="mt-4 space-y-3">
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Name</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-[12px] font-medium text-[#475569]">Start Date</label>
                  <input
                    type="date"
                    value={startDate}
                    onChange={(e) => setStartDate(e.target.value)}
                    className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
                  />
                </div>
                <div>
                  <label className="block text-[12px] font-medium text-[#475569]">End Date</label>
                  <input
                    type="date"
                    value={endDate}
                    onChange={(e) => setEndDate(e.target.value)}
                    className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
                  />
                </div>
              </div>
              <p className="text-[12px] text-[#64748B]">
                Monthly accounting periods will be automatically generated within this range.
              </p>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px] font-medium text-[#475569]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => createFyMut.mutate()}
                disabled={!name.trim() || createFyMut.isPending}
                className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
              >
                Create Fiscal Year
              </button>
            </div>
          </div>
        </div>
      )}
      </div>
    </div>
  );
}
