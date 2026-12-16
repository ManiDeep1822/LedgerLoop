import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ArOverviewPage() {
  const { data: recData, isLoading } = useQuery({
    queryKey: ["ar-receivables"],
    queryFn: ({ signal }) => api.listReceivables(signal),
  });
  const { data: glData } = useQuery({
    queryKey: ["ar-gl-recon"],
    queryFn: ({ signal }) => api.getArGlReconciliation(signal),
  });

  const items = recData?.items ?? [];
  const arGl = (glData?.ar ?? {}) as Record<string, unknown>;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Accounts Receivable Subledger
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Posted receivables reconciled against GL Control Account 1200.
          </p>
        </div>
        <div className="flex gap-2">
          <Link
            to="/ar/invoices"
            className="rounded-md bg-[#2563EB] px-3 py-1.5 text-[13px] font-medium text-white"
          >
            AR Invoices
          </Link>
          <Link
            to="/ar/receipts"
            className="rounded-md border border-[#CBD5E1] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
          >
            Receipts
          </Link>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">AR Subledger Outstanding</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(arGl.subledger_outstanding_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">GL 1200 Balance</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(arGl.gl_1200_balance_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-3.5">
          <div className="text-[11px] uppercase text-[#64748B]">GL Variance</div>
          <div className="mt-1 text-[18px] font-semibold tabular-nums">
            {formatINR(Number(arGl.variance_paise ?? 0))}
          </div>
        </div>
      </div>

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">Invoice</th>
              <th className="px-3 py-2.5">Customer</th>
              <th className="px-3 py-2.5">Due Date</th>
              <th className="px-3 py-2.5 text-right">Posted</th>
              <th className="px-3 py-2.5 text-right">Outstanding</th>
              <th className="px-3 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {isLoading ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  Loading receivables...
                </td>
              </tr>
            ) : items.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-6 text-center text-[#64748B]">
                  No posted receivables yet.
                </td>
              </tr>
            ) : (
              items.map((r) => (
                <tr key={String(r.id)} className="hover:bg-[#F8FAFC]">
                  <td className="px-3 py-2.5 font-mono text-[12px]">
                    <Link
                      to={`/ar/invoices/${r.ar_invoice_id}`}
                      className="text-[#2563EB] hover:underline"
                    >
                      {String(r.invoice_number)}
                    </Link>
                  </td>
                  <td className="px-3 py-2.5">{String(r.customer_name)}</td>
                  <td className="px-3 py-2.5">{String(r.due_date)}</td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    {formatINR(Number(r.posted_paise))}
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums font-medium">
                    {formatINR(Number(r.outstanding_paise))}
                  </td>
                  <td className="px-3 py-2.5">{String(r.status)}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      </div>
    </div>
  );
}
