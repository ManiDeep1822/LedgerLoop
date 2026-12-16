import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function InvoiceDetailPage() {
  const { id = "" } = useParams();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { data, isLoading } = useQuery({
    queryKey: ["invoice", id],
    queryFn: ({ signal }) => api.getInvoice(id, signal),
    enabled: Boolean(id),
  });
  const { data: taxData } = useQuery({
    queryKey: ["tax", "calculations", "invoice", id],
    queryFn: ({ signal }) => api.listTaxCalculations({ invoice_id: id }, signal),
    enabled: Boolean(id),
  });
  const submitApprovalMut = useMutation({
    mutationFn: () => api.submitInvoiceForApproval(id),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: ["invoice", id] });
      navigate(`/approvals/${String(res.id)}`);
    },
  });

  if (isLoading || !data) {
    return <div className="h-48 animate-pulse rounded-lg bg-[#F1F5F9]" />;
  }

  const inv = data.invoice;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/invoices" className="text-xs font-medium text-[#0F766E] hover:underline">
            ← Back to Invoices
          </Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[#0F172A]">
            {String(inv.invoice_number)}
          </h1>
          <p className="text-xs text-[#64748B]">
            Vendor: {String(inv.vendor_name || inv.vendor_id)} · Source: {String(inv.source_type)}{" "}
            · Total: {formatINR(Number(inv.total_paise ?? 0))}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {data.exception_case ? (
            <Link
              to={`/exceptions/${data.exception_case.id}`}
              className="inline-flex h-9 items-center rounded-md bg-[#0F766E] px-3 text-xs font-medium text-white"
            >
              Review exception {String(data.exception_case.id)}
            </Link>
          ) : (
            <StatusBadge value="resolved" label="Matched clean" />
          )}
        </div>
      </div>

      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">
      <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full border-collapse text-left text-[13px]">
          <thead className="bg-[#F8FAFC] text-xs font-medium text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Line</th>
              <th className="px-4 py-2.5">Description</th>
              <th className="px-4 py-2.5 text-right">Qty</th>
              <th className="px-4 py-2.5 text-right">Unit Price</th>
              <th className="px-4 py-2.5 text-right">Tax</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {data.items.map((it) => (
              <tr key={String(it.id)} className="h-11">
                <td className="px-4 py-2 font-mono text-xs">{String(it.line_ref)}</td>
                <td className="px-4 py-2 text-[#0F172A]">{String(it.description)}</td>
                <td className="px-4 py-2 text-right tabular-nums">{String(it.qty)}</td>
                <td className="px-4 py-2 text-right tabular-nums">
                  {formatINR(Number(it.unit_price_paise ?? 0))}
                </td>
                <td className="px-4 py-2 text-right tabular-nums">
                  {formatINR(Number(it.tax_paise ?? 0))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-[14px] font-semibold text-[#0F172A]">
            GST &amp; TDS Tax Calculations ({taxData?.items.length ?? 0})
          </h2>
          <div className="flex items-center gap-2 text-xs">
            <Link to="/tax/gst" className="font-medium text-[#0F766E] hover:underline">
              Compute GST
            </Link>
            <span className="text-[#CBD5E1]">|</span>
            <Link to="/tax/tds" className="font-medium text-[#0F766E] hover:underline">
              Compute TDS
            </Link>
          </div>
        </div>
        {(taxData?.items.length ?? 0) === 0 ? (
          <p className="text-xs text-[#64748B]">
            No GST or TDS computations recorded for this invoice yet.
          </p>
        ) : (
          <div className="space-y-2">
            {taxData?.items.map((tc) => (
              <div
                key={String(tc.id)}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-[#E2E8F0] px-3 py-2 text-xs"
              >
                <div>
                  <span className="font-semibold uppercase text-[#0F172A]">
                    {String(tc.tax_domain)}
                  </span>{" "}
                  · <span className="text-[#475569]">{String(tc.statutory_ref)}</span>
                  <div className="text-[11px] text-[#64748B]">{String(tc.explanation)}</div>
                </div>
                <div className="text-right font-mono tabular-nums">
                  <div className="font-semibold text-[#0F766E]">
                    Tax: {formatINR(Number(tc.tax_amount_paise ?? 0))}
                  </div>
                  <div className="text-[11px] text-[#64748B]">
                    Diff vs Vendor: {formatINR(Number(tc.difference_paise ?? 0))}
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[14px] font-semibold text-[#0F172A]">
            Procure-to-Pay Lifecycle Status
          </h2>
          {inv.approval_status === "not_submitted" && (
            <button
              type="button"
              onClick={() => submitApprovalMut.mutate()}
              disabled={submitApprovalMut.isPending}
              className="rounded-md bg-[#0F766E] px-3 py-1.5 text-xs font-medium text-white"
            >
              Submit for Approval
            </button>
          )}
        </div>
        <div className="grid gap-2 sm:grid-cols-6 text-xs">
          {[
            ["Verification", inv.verification_status],
            ["Tax Review", inv.tax_review_status],
            ["Exceptions", inv.exception_status],
            ["Approval", inv.approval_status],
            ["GL Posting", inv.posting_status],
            ["Settlement", inv.settlement_status],
          ].map(([label, val]) => (
            <div key={String(label)} className="rounded border border-[#E2E8F0] px-2.5 py-2">
              <div className="text-[10px] uppercase text-[#64748B]">{String(label)}</div>
              <div className="mt-0.5 font-medium text-[#0F172A]">{String(val ?? "—")}</div>
            </div>
          ))}
        </div>
      </section>
      </div>
    </div>
  );
}
