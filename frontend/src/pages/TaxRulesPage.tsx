import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";

export function TaxRulesPage() {
  const qc = useQueryClient();
  const [statusFilter, setStatusFilter] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data } = useQuery({
    queryKey: ["tax", "rules", statusFilter],
    queryFn: ({ signal }) => api.listTaxRules(statusFilter || undefined, signal),
  });

  const bootstrapMut = useMutation({
    mutationFn: () => api.bootstrapTaxRules(),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["tax"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const actionMut = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "review" | "activate" | "supersede" }) =>
      api.transitionTaxRule(id, action),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["tax", "rules"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const rules = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Versioned Tax Rules
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Effective-date rule versions across GST 2017, Income-tax Act 1961, and Income-tax Act 2025.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            aria-label="Filter rule status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[13px]"
          >
            <option value="">All statuses</option>
            <option value="active">Active</option>
            <option value="draft">Draft</option>
            <option value="superseded">Superseded</option>
          </select>
          <button
            type="button"
            onClick={() => bootstrapMut.mutate()}
            className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
          >
            Seed Rules
          </button>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Section</th>
              <th className="px-4 py-2.5">Regime</th>
              <th className="px-4 py-2.5">TRACES / Form</th>
              <th className="px-4 py-2.5">Effective</th>
              <th className="px-4 py-2.5">Status</th>
              <th className="px-4 py-2.5 text-right">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {rules.map((r) => (
              <tr key={String(r.id)} className="hover:bg-[#F8FAFC]">
                <td className="px-4 py-2.5 font-mono text-[12px] font-medium text-[#0F766E]">
                  <Link to={`/tax/rules/${String(r.id)}`} className="hover:underline">
                    {String(r.section_code)}
                  </Link>
                  <div className="font-sans text-[11px] text-[#64748B]">{String(r.description)}</div>
                </td>
                <td className="px-4 py-2.5 text-[#0F172A]">{String(r.regime_code)}</td>
                <td className="px-4 py-2.5 font-mono text-[12px] text-[#475569]">
                  {String(r.traces_payment_code ?? "—")} / {String(r.return_form ?? "—")}
                </td>
                <td className="px-4 py-2.5 tabular-nums text-[#475569]">
                  {String(r.effective_from)} → {String(r.effective_to ?? "Open")}
                </td>
                <td className="px-4 py-2.5">
                  <span
                    className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                      r.status === "active"
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-slate-100 text-slate-700"
                    }`}
                  >
                    {String(r.status)}
                  </span>
                </td>
                <td className="px-4 py-2.5 text-right">
                  {r.status === "active" && (
                    <button
                      type="button"
                      onClick={() => actionMut.mutate({ id: String(r.id), action: "supersede" })}
                      className="text-[12px] font-medium text-amber-700 hover:underline"
                    >
                      Supersede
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
