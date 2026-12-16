import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function GstReportPage() {
  const { data } = useQuery({
    queryKey: ["reports", "gst"],
    queryFn: ({ signal }) => api.getGstReport(signal),
  });
  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            GST Purchase &amp; Liability Register
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">{data?.disclaimer ?? ""}</p>
        </div>
        <a
          href="/api/v1/reports/gst/export.csv"
          className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
        >
          <Download className="h-3.5 w-3.5 text-[#64748B]" />
          Export CSV
        </a>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Invoice</th>
              <th className="px-4 py-2.5">Vendor</th>
              <th className="px-4 py-2.5">Supply</th>
              <th className="px-4 py-2.5 text-right">Taxable</th>
              <th className="px-4 py-2.5 text-right">CGST</th>
              <th className="px-4 py-2.5 text-right">SGST/UT</th>
              <th className="px-4 py-2.5 text-right">IGST</th>
              <th className="px-4 py-2.5 text-right">Total GST</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {items.map((r) => (
              <tr key={String(r.id)} className="hover:bg-[#F8FAFC]">
                <td className="px-4 py-2.5 font-mono text-[12px]">{String(r.invoice_number)}</td>
                <td className="px-4 py-2.5">{String(r.vendor_name)}</td>
                <td className="px-4 py-2.5">
                  {String(r.supply_type)}
                  {r.is_reverse_charge ? " (RCM)" : ""}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(r.taxable_base_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(r.cgst_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(r.sgst_paise ?? 0) + Number(r.utgst_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {formatINR(Number(r.igst_paise ?? 0))}
                </td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums font-semibold">
                  {formatINR(Number(r.total_gst_paise ?? 0))}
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
