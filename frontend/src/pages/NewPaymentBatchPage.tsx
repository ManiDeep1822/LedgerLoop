import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function NewPaymentBatchPage() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [selected, setSelected] = useState<Record<string, string>>({});
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data } = useQuery({
    queryKey: ["payables", "open-for-batch"],
    queryFn: ({ signal }) => api.listPayables(undefined, signal),
  });

  const payables = (data?.items ?? []).filter(
    (p) => Number(p.outstanding_paise ?? 0) - Number(p.reserved_paise ?? 0) > 0
  );

  const createMut = useMutation({
    mutationFn: () => {
      const items = Object.entries(selected)
        .filter(([, amt]) => Number(amt) > 0)
        .map(([payable_id, amt]) => ({
          payable_id,
          amount_paise: Math.round(Number(amt) * 100),
        }));
      return api.createPaymentBatch({ currency: "INR", items });
    },
    onSuccess: (b) => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["payment-batches"] });
      qc.invalidateQueries({ queryKey: ["payables"] });
      navigate(`/payments/${String(b.id)}`);
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
          Create Payment Batch
        </h1>
        <p className="mt-0.5 text-[13px] text-[#64748B]">
          Allocate full or partial amounts against approved, posted payables. Row-level locking prevents overpayment.
        </p>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        {payables.length === 0 ? (
          <div className="p-6 text-center text-[13px] text-[#64748B]">
            No payables with available unreserved balance.
          </div>
        ) : (
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
              <tr>
                <th className="px-4 py-2.5">Invoice</th>
                <th className="px-4 py-2.5">Vendor</th>
                <th className="px-4 py-2.5 text-right">Available</th>
                <th className="px-4 py-2.5 text-right">Allocate (INR)</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {payables.map((p) => {
                const avail = Number(p.outstanding_paise ?? 0) - Number(p.reserved_paise ?? 0);
                return (
                  <tr key={String(p.id)}>
                    <td className="px-4 py-2.5 font-mono text-[12px]">
                      {String(p.invoice_number)}
                    </td>
                    <td className="px-4 py-2.5">{String(p.vendor_name)}</td>
                    <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                      {formatINR(avail)}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <input
                        type="number"
                        min="0"
                        step="0.01"
                        placeholder={(avail / 100).toFixed(2)}
                        value={selected[String(p.id)] ?? ""}
                        onChange={(e) =>
                          setSelected((prev) => ({ ...prev, [String(p.id)]: e.target.value }))
                        }
                        className="w-36 rounded-md border border-[#E2E8F0] px-2.5 py-1 text-right text-[13px] tabular-nums"
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      <div className="flex justify-end">
        <button
          type="button"
          onClick={() => createMut.mutate()}
          disabled={
            createMut.isPending ||
            Object.values(selected).every((v) => !v || Number(v) <= 0)
          }
          className="rounded-md bg-[#0F766E] px-4 py-2 text-[13px] font-medium text-white disabled:opacity-50"
        >
          Create Draft Batch
        </button>
      </div>
      </div>
    </div>
  );
}
