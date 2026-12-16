import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ApprovalWorkflowsPage() {
  const qc = useQueryClient();
  const [name, setName] = useState("Department Policy");
  const [department, setDepartment] = useState("engineering");
  const [minAmount, setMinAmount] = useState("0");
  const [role1, setRole1] = useState("AP_LEAD");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data } = useQuery({
    queryKey: ["approval-workflows"],
    queryFn: ({ signal }) => api.listApprovalWorkflows(signal),
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.createApprovalWorkflow({
        name,
        description: "Configurable threshold & department routing",
        min_amount_paise: Math.round(Number(minAmount || 0) * 100),
        department,
        cost_center: "any",
        require_maker_checker: true,
        steps: [{ step_order: 1, required_role: role1, min_amount_paise: 0, sla_hours: 48 }],
        activate_immediately: true,
      }),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["approval-workflows"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const versions = data?.versions ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
          Approval Workflow Policies
        </h1>
        <p className="mt-0.5 text-[13px] text-[#64748B]">
          Immutable workflow versions with amount thresholds, department routing, and maker-checker controls.
        </p>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}

      <div className="grid gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 sm:grid-cols-5 items-end">
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">Workflow Name</label>
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          />
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">Department</label>
          <input
            value={department}
            onChange={(e) => setDepartment(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          />
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">Min Amount (INR)</label>
          <input
            type="number"
            value={minAmount}
            onChange={(e) => setMinAmount(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          />
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">Approver Role</label>
          <select
            value={role1}
            onChange={(e) => setRole1(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          >
            <option value="AP_LEAD">AP_LEAD</option>
            <option value="CONTROLLER">CONTROLLER</option>
            <option value="FINANCE_ADMIN">FINANCE_ADMIN</option>
          </select>
        </div>
        <button
          type="button"
          onClick={() => createMut.mutate()}
          disabled={createMut.isPending}
          className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white"
        >
          Publish Version
        </button>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Version</th>
              <th className="px-4 py-2.5">Department / CC</th>
              <th className="px-4 py-2.5 text-right">Min Amount</th>
              <th className="px-4 py-2.5">Steps</th>
              <th className="px-4 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {versions.map((v) => {
              const steps = (v.steps as Array<Record<string, unknown>>) ?? [];
              return (
                <tr key={String(v.id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-4 py-2.5 font-mono text-[12px]">
                    v{String(v.version_number)} ({String(v.id)})
                  </td>
                  <td className="px-4 py-2.5">
                    {String(v.department)} / {String(v.cost_center)}
                  </td>
                  <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                    {formatINR(Number(v.min_amount_paise ?? 0))}
                  </td>
                  <td className="px-4 py-2.5 text-[12px]">
                    {steps.map((s) => `${s.step_order}:${s.required_role}`).join(" → ")}
                  </td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                        v.status === "active"
                          ? "bg-emerald-50 text-emerald-700"
                          : "bg-slate-100 text-slate-600"
                      }`}
                    >
                      {String(v.status)}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      </div>
    </div>
  );
}
