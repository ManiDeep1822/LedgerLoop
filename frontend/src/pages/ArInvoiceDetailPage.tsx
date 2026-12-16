import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ArInvoiceDetailPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const [periodId, setPeriodId] = useState("");
  const [err, setErr] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["ar-invoice", id],
    queryFn: ({ signal }) => api.getArInvoice(id, signal),
    enabled: Boolean(id),
  });
  const { data: periodsData } = useQuery({
    queryKey: ["accounting-periods"],
    queryFn: ({ signal }) => api.listPeriods("open", signal),
  });

  const taxMut = useMutation({
    mutationFn: () => api.computeArTax(id, true),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["ar-invoice", id] });
      setErr("");
    },
    onError: (e: Error) => setErr(e.message),
  });
  const approveMut = useMutation({
    mutationFn: () => api.approveArInvoice(id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["ar-invoice", id] });
      setErr("");
    },
    onError: (e: Error) => setErr(e.message),
  });
  const recMut = useMutation({
    mutationFn: () => api.recognizeArRevenue(id, { period_id: periodId, allow_synthetic_demo: true }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["ar-invoice", id] });
      setErr("");
    },
    onError: (e: Error) => setErr(e.message),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading invoice...</div>;
  const inv = (data?.invoice ?? {}) as Record<string, unknown>;
  const lines = (data?.lines ?? []) as Array<Record<string, unknown>>;
  const rec = data?.receivable as Record<string, unknown> | null;
  const periods = (periodsData?.items ?? []) as Array<Record<string, unknown>>;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold text-[#0F172A]">
            {String(inv.invoice_number ?? "AR Invoice")}
          </h1>
          <p className="text-[12px] text-[#64748B]">
            {String(inv.customer_name ?? "")} · Tax: {String(inv.tax_status)} · Approval:{" "}
            {String(inv.approval_status)} · Revenue: {String(inv.revenue_status)}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => taxMut.mutate()}
            className="rounded border border-[#CBD5E1] bg-white px-3 py-1.5 text-[13px]"
          >
            Compute Output GST
          </button>
          {inv.approval_status === "draft" && (
            <button
              onClick={() => approveMut.mutate()}
              className="rounded bg-[#0F172A] px-3 py-1.5 text-[13px] text-white"
            >
              Approve Invoice
            </button>
          )}
          {inv.approval_status === "approved" && inv.revenue_status === "unrecognized" && (
            <>
              <select
                value={periodId}
                onChange={(e) => setPeriodId(e.target.value)}
                className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1.5 text-[13px]"
              >
                <option value="">Period...</option>
                {periods.map((p) => (
                  <option key={String(p.id)} value={String(p.id)}>
                    {String(p.name)}
                  </option>
                ))}
              </select>
              <button
                onClick={() => recMut.mutate()}
                disabled={!periodId}
                className="rounded bg-[#2563EB] px-3 py-1.5 text-[13px] text-white disabled:opacity-50"
              >
                Recognize Revenue &amp; Post GL
              </button>
            </>
          )}
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {err && <div className="rounded bg-[#FEF2F2] p-3 text-[12px] text-[#B91C1C]">{err}</div>}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Subtotal</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(inv.subtotal_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Output GST</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(inv.tax_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Invoice Total</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(inv.total_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">Receivable Outstanding</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {rec ? formatINR(Number(rec.outstanding_paise ?? 0)) : "Not posted"}
          </div>
        </div>
      </div>

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Ref</th>
              <th className="px-3 py-2.5">Description</th>
              <th className="px-3 py-2.5">HSN/SAC</th>
              <th className="px-3 py-2.5 text-right">Qty</th>
              <th className="px-3 py-2.5 text-right">Unit Price</th>
              <th className="px-3 py-2.5 text-right">Line Total</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {lines.map((ln) => (
              <tr key={String(ln.id)}>
                <td className="px-3 py-2">{String(ln.line_ref)}</td>
                <td className="px-3 py-2">{String(ln.description)}</td>
                <td className="px-3 py-2 font-mono text-[12px]">{String(ln.hsn_sac_code)}</td>
                <td className="px-3 py-2 text-right tabular-nums">{String(ln.qty)}</td>
                <td className="px-3 py-2 text-right tabular-nums">
                  {formatINR(Number(ln.unit_price_paise))}
                </td>
                <td className="px-3 py-2 text-right tabular-nums">
                  {formatINR(Number(ln.line_total_paise))}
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
