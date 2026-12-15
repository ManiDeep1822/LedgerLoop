import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function InvoiceDetailPage() {
  const { id = "" } = useParams();
  const { data, isLoading } = useQuery({
    queryKey: ["invoice", id],
    queryFn: ({ signal }) => api.getInvoice(id, signal),
    enabled: Boolean(id),
  });

  if (isLoading || !data) {
    return <div className="h-48 animate-pulse rounded-lg bg-[#F1F5F9]" />;
  }

  const inv = data.invoice;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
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
    </div>
  );
}
