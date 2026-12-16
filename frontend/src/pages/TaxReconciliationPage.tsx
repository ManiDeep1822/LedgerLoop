import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function TaxReconciliationPage() {
  const qc = useQueryClient();
  const [csvText, setCsvText] = useState(
    "supplier_gstin,invoice_number,taxable_value_paise,igst_paise,cgst_paise,sgst_paise,cess_paise\n"
  );
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data } = useQuery({
    queryKey: ["tax", "reconciliation"],
    queryFn: ({ signal }) => api.listTaxReconciliation(signal),
  });

  const importMut = useMutation({
    mutationFn: () => api.importGstr2bCsv(csvText),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["tax"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
          GSTR-2B Reconciliation
        </h1>
        <p className="mt-0.5 text-[13px] text-[#64748B]">
          Import validated GSTR-2B CSV extracts to reconcile supplier GSTINs against purchase invoices.
        </p>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
        <label className="block text-[12px] font-medium text-[#475569]">GSTR-2B CSV Payload</label>
        <textarea
          rows={4}
          value={csvText}
          onChange={(e) => setCsvText(e.target.value)}
          className="w-full rounded-md border border-[#E2E8F0] p-2.5 font-mono text-[12px]"
        />
        <button
          type="button"
          onClick={() => importMut.mutate()}
          disabled={importMut.isPending}
          className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
        >
          Import &amp; Reconcile CSV
        </button>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Supplier GSTIN</th>
              <th className="px-4 py-2.5">Invoice #</th>
              <th className="px-4 py-2.5 text-right">2B Tax</th>
              <th className="px-4 py-2.5 text-right">Discrepancy</th>
              <th className="px-4 py-2.5">Match Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {items.map((r) => (
              <tr key={String(r.id)} className="hover:bg-[#F8FAFC]">
                <td className="px-4 py-2.5 font-mono text-[12px]">{String(r.supplier_gstin)}</td>
                <td className="px-4 py-2.5 font-mono text-[12px]">{String(r.invoice_number)}</td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(r.total_gst_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(r.discrepancy_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5">
                  <span
                    className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                      r.match_status === "matched"
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-amber-50 text-amber-700"
                    }`}
                  >
                    {String(r.match_status)}
                  </span>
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
