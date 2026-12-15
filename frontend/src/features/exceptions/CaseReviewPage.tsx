import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ChevronDown, ChevronRight, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { api, ApiError } from "@/services/api";
import { cn, formatDateTime, formatINR, formatLabel, formatShortDate } from "@/lib/format";
import { StatusBadge } from "@/components/shared/StatusBadge";
import type { MemoryOperation, Proposal } from "@/types/api";
import { CorrectionDialog } from "./CorrectionDialog";

export function CaseReviewPage() {
  const { id = "" } = useParams<{ id: string }>();
  const queryClient = useQueryClient();

  const [memoryMode, setMemoryMode] = useState<"off" | "on">("on");
  const [activeProposal, setActiveProposal] = useState<Proposal | null>(null);
  const [expandedEvidence, setExpandedEvidence] = useState<Record<string, boolean>>({});
  const [correctOpen, setCorrectOpen] = useState(false);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [liveOp, setLiveOp] = useState<MemoryOperation | null>(null);

  const proposeAbortRef = useRef<AbortController | null>(null);

  const {
    data: detail,
    isLoading,
    isError,
    error,
    refetch,
  } = useQuery({
    queryKey: ["exception-detail", id],
    queryFn: ({ signal }) => api.getExceptionDetail(id, signal),
    enabled: Boolean(id),
  });

  const { data: historyData, refetch: refetchHistory } = useQuery({
    queryKey: ["exception-history", id],
    queryFn: ({ signal }) => api.getCaseHistory(id, signal),
    enabled: Boolean(id),
  });

  // Reset local proposal/op state when switching cases
  useEffect(() => {
    proposeAbortRef.current?.abort();
    setActiveProposal(null);
    setLiveOp(null);
    setDecisionError(null);
    setExpandedEvidence({});
  }, [id]);

  // Sync latest persisted proposal/op when detail loads
  useEffect(() => {
    if (detail?.latest_proposal && !activeProposal) {
      setActiveProposal(detail.latest_proposal);
      setMemoryMode(detail.latest_proposal.memory_mode);
    }
    if (detail?.latest_memory_operation && !liveOp) {
      setLiveOp(detail.latest_memory_operation);
    }
  }, [detail, activeProposal, liveOp]);

  // Bounded polling for pending/processing Hindsight outbox operation
  useEffect(() => {
    if (!liveOp || !["pending", "processing"].includes(liveOp.status)) return;
    let attempts = 0;
    const timer = window.setInterval(async () => {
      attempts += 1;
      if (attempts > 15) {
        window.clearInterval(timer);
        return;
      }
      try {
        const updated = await api.getMemoryOperation(liveOp.id);
        setLiveOp(updated);
        if (!["pending", "processing"].includes(updated.status)) {
          window.clearInterval(timer);
          refetchHistory();
        }
      } catch {
        window.clearInterval(timer);
      }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [liveOp, refetchHistory]);

  const proposeMutation = useMutation({
    mutationFn: async (mode: "off" | "on") => {
      proposeAbortRef.current?.abort();
      const controller = new AbortController();
      proposeAbortRef.current = controller;
      return api.proposeResolution(
        id,
        { memory_mode: mode, expected_version: detail?.case.version ?? 1 },
        controller.signal
      );
    },
    onSuccess: (proposal) => {
      setActiveProposal(proposal);
      refetchHistory();
    },
    onError: (err: Error) => {
      if (err.name === "AbortError") return;
      toast.error(err.message);
    },
  });

  const decisionMutation = useMutation({
    mutationFn: async (vars: { action: string; reason: string }) => {
      const idemKey = `dec-${id}-${detail?.case.version ?? 1}-${crypto.randomUUID()}`;
      return api.submitDecision(
        id,
        {
          proposal_id: activeProposal?.id ?? null,
          action: vars.action,
          reason: vars.reason,
          expected_version: detail?.case.version ?? 1,
        },
        idemKey
      );
    },
    onSuccess: (res) => {
      setDecisionError(null);
      setCorrectOpen(false);
      setLiveOp(res.memory_operation);
      queryClient.invalidateQueries({ queryKey: ["exception-detail", id] });
      queryClient.invalidateQueries({ queryKey: ["exceptions"] });
      refetchHistory();
      toast.success("Decision recorded and queued for Hindsight retention.");
    },
    onError: (err: Error) => {
      if (err instanceof ApiError && err.code === "CASE_VERSION_CONFLICT") {
        refetch();
      }
      setDecisionError(err.message);
      toast.error(err.message);
    },
  });

  const retrySyncMutation = useMutation({
    mutationFn: (opId: string) => api.retryMemoryOperation(opId),
    onSuccess: (op) => {
      setLiveOp(op);
      refetchHistory();
      toast.success(`Sync status: ${op.status}`);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  if (isLoading) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-64 animate-pulse rounded bg-[#E2E8F0]" />
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="h-96 animate-pulse rounded-lg bg-[#E2E8F0] lg:col-span-8" />
          <div className="h-96 animate-pulse rounded-lg bg-[#E2E8F0] lg:col-span-4" />
        </div>
      </div>
    );
  }

  if (isError || !detail) {
    return (
      <div className="rounded-lg border border-[#FECACA] bg-[#FEF2F2] p-6 text-sm text-[#B91C1C]">
        <p className="font-medium">{(error as Error)?.message || "Unable to load case."}</p>
        <Link to="/exceptions" className="mt-3 inline-block text-xs underline">
          Back to exceptions
        </Link>
      </div>
    );
  }

  const invLine = detail.invoice.items[0];
  const poLine = detail.po?.items[0];
  const grnLine = detail.grn.items[0];
  const currentOp = liveOp ?? detail.latest_memory_operation;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      {/* Header */}
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-[#E2E8F0] pb-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-xs text-[#64748B]">
            <Link to="/exceptions" className="hover:text-[#0F172A]">
              Exceptions
            </Link>
            <span>/</span>
            <span className="font-medium text-[#0F172A]">{detail.case.id}</span>
          </div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">
              {detail.vendor.name}
            </h1>
            <StatusBadge value={detail.case.status} />
            <StatusBadge value={detail.case.severity} />
            {detail.vendor.registration_status !== "registered" && (
              <StatusBadge value="escalated" label="Unregistered vendor" />
            )}
          </div>
        </div>
        <div className="text-right text-xs text-[#64748B]">
          <div>Invoice {detail.invoice.invoice_number}</div>
          <div className="mt-0.5 tabular-nums">
            Due {formatShortDate(detail.invoice.due_date)} · v{detail.case.version}
          </div>
        </div>
      </div>

      {/* 65% / 35% Split */}
      <div className="grid min-h-0 flex-1 gap-6 lg:grid-cols-12">
        {/* Left 65% (8 cols): Comparison, Findings, Safety Checks, Activity */}
        <div className="min-w-0 space-y-5 lg:col-span-8 lg:h-full lg:overflow-y-auto lg:pr-1">
          {/* 3-Way Comparison Table */}
          <section className="rounded-lg border border-[#E2E8F0] bg-white">
            <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
              <div>
                <h2 className="text-sm font-semibold text-[#0F172A]">
                  Three-way invoice comparison
                </h2>
                <p className="text-xs text-[#64748B]">
                  {detail.po ? `PO ${detail.po.id}` : "No PO linked"} · Invoice{" "}
                  {detail.invoice.invoice_number} · GRN records: {detail.grn.count}
                </p>
              </div>
              <div className="text-right">
                <div className="text-xs text-[#64748B]">Invoice total</div>
                <div className="text-base font-semibold text-[#0F172A] tabular-nums">
                  {formatINR(detail.invoice.total_paise)}
                </div>
              </div>
            </div>

            <div className="overflow-x-auto">
              <table className="w-full border-collapse text-left text-[13px]">
                <thead>
                  <tr className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-xs font-medium text-[#64748B]">
                    <th className="px-4 py-2">Field</th>
                    <th className="px-4 py-2 text-right">Invoice</th>
                    <th className="px-4 py-2 text-right">PO</th>
                    <th className="px-4 py-2 text-right">GRN</th>
                    <th className="px-4 py-2 text-right">Delta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0] tabular-nums">
                  <tr>
                    <td className="px-4 py-2.5 font-medium text-[#475569]">Quantity</td>
                    <td className="px-4 py-2.5 text-right">{invLine?.qty ?? "—"}</td>
                    <td className="px-4 py-2.5 text-right">{poLine?.ordered_qty ?? "—"}</td>
                    <td className="px-4 py-2.5 text-right">
                      {grnLine ? grnLine.received_qty : "Missing"}
                    </td>
                    <td
                      className={cn(
                        "px-4 py-2.5 text-right font-medium",
                        !grnLine || (invLine && grnLine.received_qty < invLine.qty)
                          ? "text-[#B91C1C]"
                          : "text-[#166534]"
                      )}
                    >
                      {!grnLine
                        ? "No GRN"
                        : invLine
                          ? `${grnLine.received_qty - invLine.qty}`
                          : "0"}
                    </td>
                  </tr>
                  <tr>
                    <td className="px-4 py-2.5 font-medium text-[#475569]">Unit price</td>
                    <td className="px-4 py-2.5 text-right">
                      {invLine ? formatINR(invLine.unit_price_paise) : "—"}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      {poLine ? formatINR(poLine.unit_price_paise) : "—"}
                    </td>
                    <td className="px-4 py-2.5 text-right text-[#64748B]">—</td>
                    <td
                      className={cn(
                        "px-4 py-2.5 text-right font-medium",
                        invLine && poLine && invLine.unit_price_paise !== poLine.unit_price_paise
                          ? "text-[#92400E]"
                          : "text-[#166534]"
                      )}
                    >
                      {invLine && poLine
                        ? formatINR(invLine.unit_price_paise - poLine.unit_price_paise)
                        : "—"}
                    </td>
                  </tr>
                  <tr>
                    <td className="px-4 py-2.5 font-medium text-[#475569]">Extra charges</td>
                    <td className="px-4 py-2.5 text-right">
                      {invLine ? formatINR(invLine.extra_charge_paise) : "—"}
                    </td>
                    <td className="px-4 py-2.5 text-right">{formatINR(0)}</td>
                    <td className="px-4 py-2.5 text-right text-[#64748B]">—</td>
                    <td
                      className={cn(
                        "px-4 py-2.5 text-right font-medium",
                        invLine && invLine.extra_charge_paise > 0
                          ? "text-[#92400E]"
                          : "text-[#166534]"
                      )}
                    >
                      {invLine && invLine.extra_charge_paise > 0
                        ? `+${formatINR(invLine.extra_charge_paise)}`
                        : "₹0"}
                    </td>
                  </tr>
                  <tr>
                    <td className="px-4 py-2.5 font-medium text-[#475569]">Tax</td>
                    <td className="px-4 py-2.5 text-right">
                      {formatINR(detail.invoice.tax_paise)}
                    </td>
                    <td className="px-4 py-2.5 text-right text-[#64748B]">—</td>
                    <td className="px-4 py-2.5 text-right text-[#64748B]">—</td>
                    <td className="px-4 py-2.5 text-right text-[#475569]">
                      {invLine ? formatINR(detail.invoice.tax_paise - invLine.tax_paise) : "—"}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </section>

          {/* Deterministic Findings */}
          <section className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <h2 className="text-sm font-semibold text-[#0F172A]">Deterministic findings</h2>
            {detail.case.findings.length === 0 ? (
              <p className="mt-2 text-xs text-[#64748B]">No discrepancies detected.</p>
            ) : (
              <ul className="mt-3 divide-y divide-[#E2E8F0]">
                {detail.case.findings.map((f, idx) => (
                  <li key={idx} className="flex items-start justify-between gap-3 py-2.5">
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-[13px] font-medium text-[#0F172A]">
                          {formatLabel(f.finding_type)}
                        </span>
                        <StatusBadge value={f.severity} />
                      </div>
                      <p className="mt-0.5 text-xs text-[#475569]">{f.message}</p>
                    </div>
                    <span className="shrink-0 text-xs font-medium text-[#0F172A] tabular-nums">
                      {f.delta}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </section>

          {/* Safety Checks */}
          <section className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <h2 className="text-sm font-semibold text-[#0F172A]">
              Policy & deterministic safety checks
            </h2>
            <div className="mt-3 grid gap-2 text-xs sm:grid-cols-2">
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
                <div className="text-[#64748B]">Active policy</div>
                <div className="mt-0.5 font-medium text-[#0F172A]">
                  {detail.policy?.version ?? "POL-2026-Q4"} · GRN required:{" "}
                  {detail.policy?.require_grn ? "Yes" : "No"}
                </div>
              </div>
              <div className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
                <div className="text-[#64748B]">Vendor compliance</div>
                <div className="mt-0.5 font-medium text-[#0F172A]">
                  {detail.vendor.registration_status} · {detail.vendor.written_terms}
                </div>
              </div>
            </div>
          </section>

          {/* Recent Activity */}
          <section className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <h2 className="text-sm font-semibold text-[#0F172A]">Case audit history</h2>
            <ul className="mt-3 max-h-64 space-y-2.5 overflow-y-auto pr-1 text-xs">
              {(historyData?.items ?? []).map((ev) => (
                <li
                  key={ev.id}
                  className="flex items-start justify-between gap-3 border-b border-[#F1F5F9] pb-2 last:border-0"
                >
                  <div>
                    <span className="font-medium text-[#0F172A]">
                      {formatLabel(ev.event_type)}
                    </span>
                    <span className="ml-2 text-[#64748B]">by {ev.actor}</span>
                  </div>
                  <span className="shrink-0 text-[#64748B] tabular-nums">
                    {formatDateTime(ev.created_at)}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </div>

        {/* Right 35% (4 cols): Recommendation, Evidence, Actions, Sync */}
        <div className="min-w-0 space-y-4 lg:col-span-4 lg:h-full lg:overflow-y-auto lg:pr-1">
          <section className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-[#0F172A]">Recommendation</h2>
              <div
                className="inline-flex rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-0.5 text-xs"
                role="group"
                aria-label="Hindsight memory mode"
              >
                {(["off", "on"] as const).map((mode) => (
                  <button
                    key={mode}
                    type="button"
                    onClick={() => setMemoryMode(mode)}
                    className={cn(
                      "rounded px-2.5 py-1 font-medium uppercase transition-colors",
                      memoryMode === mode
                        ? "bg-white text-[#0F172A] shadow-xs"
                        : "text-[#64748B] hover:text-[#0F172A]"
                    )}
                  >
                    {mode}
                  </button>
                ))}
              </div>
            </div>

            <button
              type="button"
              disabled={proposeMutation.isPending}
              onClick={() => proposeMutation.mutate(memoryMode)}
              className="h-9 w-full rounded-md bg-[#0F766E] px-3 text-[13px] font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
            >
              {proposeMutation.isPending
                ? "Generating recommendation..."
                : `Generate recommendation (Memory ${memoryMode.toUpperCase()})`}
            </button>

            {activeProposal ? (
              <div className="space-y-3 border-t border-[#E2E8F0] pt-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold text-[#0F172A]">
                    {formatLabel(activeProposal.final_action)}
                  </span>
                  <StatusBadge value={activeProposal.evidence_status} />
                </div>

                <p className="text-[13px] leading-relaxed text-[#475569]">
                  {activeProposal.rationale}
                </p>

                {activeProposal.gate_overridden && (
                  <div className="rounded border border-[#FDE68A] bg-[#FFFBEB] px-3 py-2 text-xs text-[#92400E]">
                    Deterministic policy gate overrode raw proposal (
                    {formatLabel(activeProposal.raw_action)}).
                  </div>
                )}

                {activeProposal.safety_flags_json.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {activeProposal.safety_flags_json.map((flag) => (
                      <span
                        key={flag}
                        className="rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[11px] text-[#475569]"
                      >
                        {formatLabel(flag)}
                      </span>
                    ))}
                  </div>
                )}

                {/* Retrieved Hindsight Evidence */}
                <div className="border-t border-[#E2E8F0] pt-3">
                  <div className="text-xs font-semibold text-[#0F172A]">
                    Retrieved Hindsight evidence ({activeProposal.retrieved_evidence_json.length})
                  </div>
                  {activeProposal.retrieved_evidence_json.length === 0 ? (
                    <p className="mt-1 text-xs text-[#64748B]">
                      {activeProposal.memory_mode === "off"
                        ? "Memory OFF: historical retrieval skipped."
                        : "No verified Hindsight precedents retrieved for this case."}
                    </p>
                  ) : (
                    <ul className="mt-2 space-y-2">
                      {activeProposal.retrieved_evidence_json.map((ev) => {
                        const isOpen = Boolean(expandedEvidence[ev.memory_id]);
                        return (
                          <li
                            key={ev.memory_id}
                            className="rounded border border-[#E2E8F0] bg-[#F8FAFC] p-2.5 text-xs"
                          >
                            <button
                              type="button"
                              onClick={() =>
                                setExpandedEvidence((prev) => ({
                                  ...prev,
                                  [ev.memory_id]: !isOpen,
                                }))
                              }
                              className="flex w-full items-center justify-between text-left font-medium text-[#0F172A]"
                            >
                              <span>
                                {ev.source_case_id} · {ev.date || "Undated"}
                              </span>
                              {isOpen ? (
                                <ChevronDown className="h-3.5 w-3.5 text-[#64748B]" />
                              ) : (
                                <ChevronRight className="h-3.5 w-3.5 text-[#64748B]" />
                              )}
                            </button>
                            <div className="mt-1 text-[#475569]">
                              {formatLabel(ev.decision_action)} ·{" "}
                              {ev.applicable ? "Applicable" : "Excluded"}
                            </div>
                            {isOpen && (
                              <div className="mt-2 space-y-1 border-t border-[#E2E8F0] pt-2 text-[11px] text-[#475569]">
                                <div>
                                  <span className="font-medium">Memory ID:</span> {ev.memory_id}
                                </div>
                                <div>
                                  <span className="font-medium">Policy:</span> {ev.policy_version}
                                </div>
                                <div>
                                  <span className="font-medium">Reason:</span> {ev.reason}
                                </div>
                              </div>
                            )}
                          </li>
                        );
                      })}
                    </ul>
                  )}
                </div>
              </div>
            ) : (
              <p className="text-xs text-[#64748B]">
                Run a recommendation in OFF or ON mode to compare deterministic facts with
                Hindsight precedents.
              </p>
            )}

            {/* Human Review Actions */}
            <div className="space-y-2 border-t border-[#E2E8F0] pt-3">
              <div className="text-xs font-medium text-[#475569]">Reviewer decision</div>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={decisionMutation.isPending || !activeProposal}
                  onClick={() =>
                    decisionMutation.mutate({
                      action: activeProposal?.final_action ?? "escalate",
                      reason: `Accepted ${formatLabel(activeProposal?.final_action)} recommendation after reviewing case facts.`,
                    })
                  }
                  className="h-9 rounded-md border border-[#E2E8F0] bg-white px-3 text-[13px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-40"
                >
                  Accept
                </button>
                <button
                  type="button"
                  disabled={decisionMutation.isPending}
                  onClick={() => setCorrectOpen(true)}
                  className="h-9 rounded-md border border-[#E2E8F0] bg-white px-3 text-[13px] font-medium text-[#0F172A] hover:bg-[#F8FAFC] disabled:opacity-40"
                >
                  Correct
                </button>
              </div>
              <button
                type="button"
                disabled={decisionMutation.isPending}
                onClick={() =>
                  decisionMutation.mutate({
                    action: "escalate",
                    reason: "Escalated by AP reviewer for authorized controller review.",
                  })
                }
                className="h-9 w-full rounded-md border border-[#E2E8F0] bg-[#F8FAFC] px-3 text-[13px] font-medium text-[#475569] hover:bg-[#F1F5F9] disabled:opacity-40"
              >
                Escalate
              </button>
              {decisionError && (
                <div className="rounded border border-[#FECACA] bg-[#FEF2F2] px-2.5 py-2 text-xs text-[#B91C1C]">
                  {decisionError}
                </div>
              )}
            </div>
          </section>

          {/* Memory Sync Status Card */}
          <section className="rounded-lg border border-[#E2E8F0] bg-white p-4">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-[#0F172A]">Memory sync</span>
              {currentOp ? (
                <StatusBadge value={currentOp.status} />
              ) : (
                <span className="text-xs text-[#64748B]">Not queued</span>
              )}
            </div>
            {currentOp && (
              <div className="mt-2 space-y-1 text-xs text-[#64748B]">
                <div>Bank: {currentOp.bank_id}</div>
                {currentOp.provider_operation_id && (
                  <div className="truncate">Op ID: {currentOp.provider_operation_id}</div>
                )}
                {currentOp.last_error && (
                  <div className="rounded border border-[#FECACA] bg-[#FEF2F2] p-2 text-[#B91C1C]">
                    {currentOp.last_error}
                  </div>
                )}
                {currentOp.status === "failed" && (
                  <button
                    type="button"
                    disabled={retrySyncMutation.isPending}
                    onClick={() => retrySyncMutation.mutate(currentOp.id)}
                    className="mt-1 inline-flex items-center gap-1.5 rounded border border-[#E2E8F0] bg-white px-2.5 py-1 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
                  >
                    <RefreshCw className="h-3 w-3" />
                    Retry sync
                  </button>
                )}
              </div>
            )}
          </section>
        </div>
      </div>

      <CorrectionDialog
        open={correctOpen}
        onOpenChange={setCorrectOpen}
        defaultAction={activeProposal?.final_action ?? "hold"}
        isSubmitting={decisionMutation.isPending}
        errorMessage={decisionError}
        onSubmit={(action, reason) => decisionMutation.mutate({ action, reason })}
      />
    </div>
  );
}
