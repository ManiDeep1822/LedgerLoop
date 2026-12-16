import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ApprovalDetailPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const [comment, setComment] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["approval", id],
    queryFn: ({ signal }) => api.getApprovalDetail(id, signal),
    enabled: Boolean(id),
  });

  const decideMut = useMutation({
    mutationFn: (decision: "approved" | "rejected") =>
      api.decideApproval(id, { decision, comment }),
    onSuccess: () => {
      setErrorMsg(null);
      setComment("");
      qc.invalidateQueries({ queryKey: ["approval", id] });
      qc.invalidateQueries({ queryKey: ["approvals"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading approval...</div>;
  if (!data) return <div className="p-6 text-[13px] text-red-600">Approval not found.</div>;

  const ins = data.instance as Record<string, unknown>;
  const inv = data.invoice as Record<string, unknown>;
  const steps = (data.steps as Array<Record<string, unknown>>) ?? [];
  const decisions = (data.decisions as Array<Record<string, unknown>>) ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-mono text-[20px] font-semibold text-[#0F172A]">
            {String(ins.id)} · {String(inv.invoice_number)}
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Amount: {formatINR(Number(inv.total_paise ?? 0))} · Status: {String(ins.status)} · Step{" "}
            {String(ins.current_step_order)}
          </p>
        </div>
        <Link
          to="/approvals"
          className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
        >
          Back to Inbox
        </Link>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}

      {ins.status === "pending" && (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
          <div className="text-[13px] font-semibold text-[#0F172A]">Record Step Decision</div>
          <input
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Approval or rejection comment..."
            className="w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
          />
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => decideMut.mutate("approved")}
              disabled={decideMut.isPending}
              className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white"
            >
              Approve Step
            </button>
            <button
              type="button"
              onClick={() => decideMut.mutate("rejected")}
              disabled={decideMut.isPending}
              className="rounded-md border border-red-300 bg-red-50 px-3 py-1.5 text-[13px] font-medium text-red-700"
            >
              Reject
            </button>
          </div>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <h2 className="text-[14px] font-semibold text-[#0F172A]">Workflow Steps</h2>
          <div className="mt-3 space-y-2 text-[13px]">
            {steps.map((s) => (
              <div
                key={String(s.step_order)}
                className="flex items-center justify-between rounded border border-[#E2E8F0] px-3 py-2"
              >
                <span>
                  Step {String(s.step_order)} · {String(s.required_role)}
                </span>
                <span className="text-[12px] text-[#64748B]">
                  Min {formatINR(Number(s.min_amount_paise ?? 0))}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <h2 className="text-[14px] font-semibold text-[#0F172A]">Decision History</h2>
          {decisions.length === 0 ? (
            <p className="mt-3 text-[13px] text-[#64748B]">No decisions recorded yet.</p>
          ) : (
            <div className="mt-3 space-y-2 text-[13px]">
              {decisions.map((d) => (
                <div key={String(d.id)} className="rounded border border-[#E2E8F0] px-3 py-2">
                  <div className="font-medium">
                    Step {String(d.step_order)} · {String(d.decision)}
                  </div>
                  <div className="text-[12px] text-[#64748B]">{String(d.comment || "—")}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
      </div>
    </div>
  );
}
