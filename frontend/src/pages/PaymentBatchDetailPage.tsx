import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function PaymentBatchDetailPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [exportNotice, setExportNotice] = useState<string | null>(null);
  const [utr, setUtr] = useState("UTR-DEMO-001");
  const [settleDate, setSettleDate] = useState("2026-04-15");
  const [periodId, setPeriodId] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["payment-batch", id],
    queryFn: ({ signal }) => api.getPaymentBatchDetail(id, signal),
    enabled: Boolean(id),
  });
  const { data: periodsData } = useQuery({
    queryKey: ["accounting", "periods", "open"],
    queryFn: ({ signal }) => api.listPeriods("open", signal),
  });

  const openPeriods = periodsData?.items ?? [];
  const effectivePeriodId = periodId || (openPeriods[0]?.id ? String(openPeriods[0].id) : "");

  const actionMut = useMutation({
    mutationFn: async (action: "submit" | "authorize" | "export" | "cancel") => {
      if (action === "submit") return api.submitPaymentBatch(id);
      if (action === "authorize") return api.authorizePaymentBatch(id);
      if (action === "cancel") return api.cancelPaymentBatch(id);
      return api.exportPaymentBatch(id);
    },
    onSuccess: (res, action) => {
      setErrorMsg(null);
      if (action === "export") {
        setExportNotice(
          `Generic CSV Demo Export v${String(res.export_version)} generated (SHA-256: ${String(
            res.sha256_checksum
          ).slice(0, 12)}...). Export does NOT settle payments.`
        );
      }
      qc.invalidateQueries({ queryKey: ["payment-batch", id] });
      qc.invalidateQueries({ queryKey: ["payables"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const settleMut = useMutation({
    mutationFn: ({ itemId, amount }: { itemId: string; amount: number }) =>
      api.recordSettlement(id, {
        payment_item_id: itemId,
        settlement_date: settleDate,
        utr_reference: utr,
        confirmed_amount_paise: amount,
        period_id: effectivePeriodId,
        status: "verified",
      }),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["payment-batch", id] });
      qc.invalidateQueries({ queryKey: ["payables"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading batch...</div>;
  if (!data) return <div className="p-6 text-[13px] text-red-600">Batch not found.</div>;

  const batch = data.batch as Record<string, unknown>;
  const items = (data.items as Array<Record<string, unknown>>) ?? [];
  const settlements = (data.settlements as Array<Record<string, unknown>>) ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="font-mono text-[20px] font-semibold text-[#0F172A]">
            {String(batch.batch_number)} · {String(batch.status)}
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Total: {formatINR(Number(batch.total_amount_paise ?? 0))} · Generic CSV demo export only (no live bank transmission).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/payments"
            className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium"
          >
            All Batches
          </Link>
          {batch.status === "draft" && (
            <button
              type="button"
              onClick={() => actionMut.mutate("submit")}
              className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white"
            >
              Submit for Authorization
            </button>
          )}
          {batch.status === "pending_authorization" && (
            <button
              type="button"
              onClick={() => actionMut.mutate("authorize")}
              className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white"
            >
              Authorize (Checker)
            </button>
          )}
          {(batch.status === "authorized" || batch.status === "exported") && (
            <button
              type="button"
              onClick={() => actionMut.mutate("export")}
              className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
            >
              Export Generic CSV
            </button>
          )}
          {batch.status !== "settled" && batch.status !== "cancelled" && (
            <button
              type="button"
              onClick={() => actionMut.mutate("cancel")}
              className="rounded-md border border-red-200 bg-red-50 px-3 py-1.5 text-[13px] font-medium text-red-700"
            >
              Cancel Batch
            </button>
          )}
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}
      {exportNotice && (
        <div className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-[12px] text-amber-900">
          {exportNotice}
        </div>
      )}

      {(batch.status === "exported" || batch.status === "partially_settled") && (
        <div className="grid gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 sm:grid-cols-3">
          <div>
            <label className="block text-[12px] font-medium text-[#475569]">UTR Reference</label>
            <input
              value={utr}
              onChange={(e) => setUtr(e.target.value)}
              className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
            />
          </div>
          <div>
            <label className="block text-[12px] font-medium text-[#475569]">Settlement Date</label>
            <input
              type="date"
              value={settleDate}
              onChange={(e) => setSettleDate(e.target.value)}
              className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
            />
          </div>
          <div>
            <label className="block text-[12px] font-medium text-[#475569]">Open Period</label>
            <select
              value={effectivePeriodId}
              onChange={(e) => setPeriodId(e.target.value)}
              className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
            >
              {openPeriods.map((p) => (
                <option key={String(p.id)} value={String(p.id)}>
                  {String(p.name)}
                </option>
              ))}
            </select>
          </div>
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Reference</th>
              <th className="px-4 py-2.5">Vendor</th>
              <th className="px-4 py-2.5">Authorized Bank</th>
              <th className="px-4 py-2.5 text-right">Amount</th>
              <th className="px-4 py-2.5">Status</th>
              <th className="px-4 py-2.5 text-right">Settlement</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {items.map((it) => (
              <tr key={String(it.id)}>
                <td className="px-4 py-2.5 font-mono text-[12px]">{String(it.payment_reference)}</td>
                <td className="px-4 py-2.5">{String(it.vendor_name)}</td>
                <td className="px-4 py-2.5 font-mono text-[12px]">
                  {String(it.authorized_bank_masked || "—")} ({String(it.authorized_bank_ifsc || "—")})
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(it.allocated_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5">{String(it.status)}</td>
                <td className="px-4 py-2.5 text-right">
                  {it.status === "exported" && effectivePeriodId && (
                    <button
                      type="button"
                      onClick={() =>
                        settleMut.mutate({
                          itemId: String(it.id),
                          amount: Number(it.allocated_paise ?? 0),
                        })
                      }
                      className="text-[12px] font-medium text-[#0F766E] hover:underline"
                    >
                      Verify Settlement
                    </button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {settlements.length > 0 && (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px]">
          <div className="font-semibold text-[#0F172A]">Settlement Evidences</div>
          <div className="mt-2 space-y-1.5">
            {settlements.map((s) => (
              <div key={String(s.id)} className="flex items-center justify-between">
                <span>
                  UTR {String(s.utr_reference)} · {String(s.settlement_date)} ({String(s.status)})
                </span>
                <span className="font-mono tabular-nums">
                  {formatINR(Number(s.confirmed_amount_paise ?? 0))}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
      </div>
    </div>
  );
}
