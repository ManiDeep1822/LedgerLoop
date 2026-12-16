import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function TaxGstPage() {
  const qc = useQueryClient();
  const [invoiceId, setInvoiceId] = useState("");
  const [hsnSacCode, setHsnSacCode] = useState("998314");
  const [posState, setPosState] = useState("");
  const [pricingMode, setPricingMode] = useState("exclusive");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: invData } = useQuery({
    queryKey: ["invoices", "for-tax"],
    queryFn: ({ signal }) => api.listInvoices({}, signal),
  });
  const { data: hsnData } = useQuery({
    queryKey: ["tax", "hsn-sac"],
    queryFn: ({ signal }) => api.listHsnSac(signal),
  });
  const { data: calcData } = useQuery({
    queryKey: ["tax", "calculations", "gst"],
    queryFn: ({ signal }) => api.listTaxCalculations({ tax_domain: "gst" }, signal),
  });

  const invoices = invData?.items ?? [];
  const effectiveInvId = invoiceId || (invoices[0]?.id ? String(invoices[0].id) : "");

  const computeMut = useMutation({
    mutationFn: () =>
      api.computeInvoiceGst(effectiveInvId, {
        hsn_sac_code: hsnSacCode || null,
        place_of_supply_state: posState || null,
        pricing_mode: pricingMode,
      }),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["tax"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const codes = [...(hsnData?.sac ?? []), ...(hsnData?.hsn ?? [])];
  const calcs = calcData?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
          GST Determination Engine
        </h1>
        <p className="mt-0.5 text-[13px] text-[#64748B]">
          Place-of-supply CGST/SGST/UTGST/IGST computation, RCM detection, and Sec 17(5) ITC tagging.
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
          <label className="block text-[12px] font-medium text-[#475569]">Invoice</label>
          <select
            aria-label="Invoice"
            value={effectiveInvId}
            onChange={(e) => setInvoiceId(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          >
            {invoices.length === 0 ? (
              <option value="">No invoices</option>
            ) : (
              invoices.map((inv) => (
                <option key={String(inv.id)} value={String(inv.id)}>
                  {String(inv.invoice_number)} ({formatINR(Number(inv.total_paise ?? 0))})
                </option>
              ))
            )}
          </select>
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">HSN / SAC</label>
          <select
            aria-label="HSN or SAC"
            value={hsnSacCode}
            onChange={(e) => setHsnSacCode(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          >
            {codes.map((c) => (
              <option key={String(c.id)} value={String(c.code)}>
                {String(c.code)} — {String(c.description).slice(0, 28)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">PoS State (optional)</label>
          <input
            value={posState}
            onChange={(e) => setPosState(e.target.value)}
            placeholder="e.g. 27, 29, 04"
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          />
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">Pricing Mode</label>
          <select
            aria-label="Pricing Mode"
            value={pricingMode}
            onChange={(e) => setPricingMode(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
          >
            <option value="exclusive">Tax Exclusive</option>
            <option value="inclusive">Tax Inclusive</option>
          </select>
        </div>
        <button
          type="button"
          onClick={() => computeMut.mutate()}
          disabled={!effectiveInvId || computeMut.isPending}
          className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
        >
          Compute GST
        </button>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Ref / Supply</th>
              <th className="px-4 py-2.5 text-right">Taxable Base</th>
              <th className="px-4 py-2.5 text-right">CGST</th>
              <th className="px-4 py-2.5 text-right">SGST/UTGST</th>
              <th className="px-4 py-2.5 text-right">IGST</th>
              <th className="px-4 py-2.5 text-right">Vendor Diff</th>
              <th className="px-4 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {calcs.map((c) => (
              <tr key={String(c.id)} className="hover:bg-[#F8FAFC]">
                <td className="px-4 py-2.5">
                  <div className="font-medium text-[#0F172A]">{String(c.statutory_ref)}</div>
                  <div className="text-[11px] text-[#64748B]">{String(c.explanation)}</div>
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(c.taxable_base_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(c.cgst_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(c.sgst_paise ?? 0) + Number(c.utgst_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(c.igst_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(c.difference_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5">
                  <span
                    className={`rounded px-2 py-0.5 text-[11px] font-medium ${
                      c.status === "computed"
                        ? "bg-emerald-50 text-emerald-700"
                        : "bg-amber-50 text-amber-700"
                    }`}
                  >
                    {String(c.status)}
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
