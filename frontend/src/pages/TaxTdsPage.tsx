import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function TaxTdsPage() {
  const qc = useQueryClient();
  const [invoiceId, setInvoiceId] = useState("");
  const [categoryCode, setCategoryCode] = useState("TDS_CONTRACTOR");
  const [creditDate, setCreditDate] = useState("2026-04-15");
  const [paymentDate, setPaymentDate] = useState("");
  const [deducteeType, setDeducteeType] = useState("company_firm");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: invData } = useQuery({
    queryKey: ["invoices", "for-tds"],
    queryFn: ({ signal }) => api.listInvoices({}, signal),
  });
  const { data: calcData } = useQuery({
    queryKey: ["tax", "calculations", "tds"],
    queryFn: ({ signal }) => api.listTaxCalculations({ tax_domain: "tds" }, signal),
  });

  const invoices = invData?.items ?? [];
  const effectiveInvId = invoiceId || (invoices[0]?.id ? String(invoices[0].id) : "");

  const computeMut = useMutation({
    mutationFn: () =>
      api.computeInvoiceTds(effectiveInvId, {
        category_code: categoryCode,
        credit_date: creditDate,
        payment_date: paymentDate || null,
        deductee_type: deducteeType,
      }),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["tax"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const calcs = calcData?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
          TDS Engine (IT Act 1961 &amp; 2025 Sec 393)
        </h1>
        <p className="mt-0.5 text-[13px] text-[#64748B]">
          Selects statutory regime from min(credit date, payment date) with cumulative FY thresholds.
        </p>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}

      <div className="grid gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 sm:grid-cols-6 items-end">
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">Invoice</label>
          <select
            aria-label="Invoice"
            value={effectiveInvId}
            onChange={(e) => setInvoiceId(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2 py-1.5 text-[13px]"
          >
            {invoices.map((inv) => (
              <option key={String(inv.id)} value={String(inv.id)}>
                {String(inv.invoice_number)}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">TDS Category</label>
          <select
            aria-label="TDS Category"
            value={categoryCode}
            onChange={(e) => setCategoryCode(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2 py-1.5 text-[13px]"
          >
            <option value="TDS_CONTRACTOR">Contractor (194C / 393-T6)</option>
            <option value="TDS_TECHNICAL">Technical (194J(a) / 1021)</option>
            <option value="TDS_PROFESSIONAL">Professional (194J(b) / 1022)</option>
            <option value="TDS_RENT_PLANT">Rent Plant (194I(a) / 1008)</option>
            <option value="TDS_RENT_PROPERTY">Rent Property (194I(b) / 1008)</option>
            <option value="TDS_COMMISSION">Commission (194H / 1006)</option>
            <option value="TDS_GOODS_PURCHASE">Goods (194Q / 1035)</option>
          </select>
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">Credit Date</label>
          <input
            type="date"
            value={creditDate}
            onChange={(e) => setCreditDate(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2 py-1.5 text-[13px]"
          />
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">Payment Date</label>
          <input
            type="date"
            value={paymentDate}
            onChange={(e) => setPaymentDate(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2 py-1.5 text-[13px]"
          />
        </div>
        <div>
          <label className="block text-[12px] font-medium text-[#475569]">Deductee</label>
          <select
            aria-label="Deductee"
            value={deducteeType}
            onChange={(e) => setDeducteeType(e.target.value)}
            className="mt-1 w-full rounded-md border border-[#E2E8F0] px-2 py-1.5 text-[13px]"
          >
            <option value="company_firm">Company / Firm</option>
            <option value="individual_huf">Individual / HUF</option>
            <option value="non_resident">Non-Resident (Specialist)</option>
          </select>
        </div>
        <button
          type="button"
          onClick={() => computeMut.mutate()}
          disabled={!effectiveInvId || computeMut.isPending}
          className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
        >
          Compute TDS
        </button>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Statutory Ref</th>
              <th className="px-4 py-2.5">Trigger Date</th>
              <th className="px-4 py-2.5 text-right">Gross Base</th>
              <th className="px-4 py-2.5 text-right">TDS Deducted</th>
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
                <td className="px-4 py-2.5 tabular-nums text-[#475569]">
                  {String(c.trigger_event_date ?? c.effective_date)}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(c.taxable_base_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums font-semibold text-[#0F766E]">
                  {formatINR(Number(c.tax_amount_paise ?? 0))}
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
