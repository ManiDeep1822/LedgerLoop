import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function TaxRuleDetailPage() {
  const { id = "" } = useParams();
  const { data: rule, isLoading } = useQuery({
    queryKey: ["tax", "rule", id],
    queryFn: ({ signal }) => api.getTaxRuleDetail(id, signal),
    enabled: Boolean(id),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading rule...</div>;
  if (!rule) return <div className="p-6 text-[13px] text-red-600">Rule not found.</div>;

  const rates = (rule.rates as Array<Record<string, unknown>>) ?? [];
  const src = rule.regulatory_source as Record<string, unknown> | null;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex items-center justify-between">
        <div>
          <h1 className="font-mono text-[20px] font-semibold text-[#0F172A]">
            {String(rule.section_code)} (v{String(rule.version_number)})
          </h1>
          <p className="mt-0.5 text-[13px] text-[#475569]">{String(rule.description)}</p>
        </div>
        <Link
          to="/tax/rules"
          className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A]"
        >
          Back to Rules
        </Link>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid gap-4 rounded-lg border border-[#E2E8F0] bg-white p-4 sm:grid-cols-4 text-[13px]">
        <div>
          <div className="text-[11px] uppercase text-[#64748B]">Status</div>
          <div className="mt-1 font-semibold">{String(rule.status)}</div>
        </div>
        <div>
          <div className="text-[11px] uppercase text-[#64748B]">Effective Window</div>
          <div className="mt-1 tabular-nums">
            {String(rule.effective_from)} → {String(rule.effective_to ?? "Open")}
          </div>
        </div>
        <div>
          <div className="text-[11px] uppercase text-[#64748B]">Single / Annual Threshold</div>
          <div className="mt-1 tabular-nums">
            {formatINR(Number(rule.single_txn_threshold_paise ?? 0))} /{" "}
            {formatINR(Number(rule.annual_threshold_paise ?? 0))}
          </div>
        </div>
        <div>
          <div className="text-[11px] uppercase text-[#64748B]">No-PAN Rate</div>
          <div className="mt-1 tabular-nums">
            {(Number(rule.higher_rate_no_pan_bps ?? 0) / 100).toFixed(2)}%
          </div>
        </div>
      </div>

      {src && (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px]">
          <div className="text-[12px] font-semibold text-[#0F172A]">Regulatory Source</div>
          <div className="mt-1 text-[#475569]">{String(src.legislation_ref)}</div>
          <div className="mt-1 text-[12px] text-[#64748B]">
            URL: {String(src.source_url)} · Review Status: {String(src.professional_review_status)}
          </div>
        </div>
      )}

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            <tr>
              <th className="px-4 py-2.5">Component</th>
              <th className="px-4 py-2.5 text-right">Rate</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {rates.map((rt) => (
              <tr key={String(rt.id)}>
                <td className="px-4 py-2.5 font-mono text-[12px]">{String(rt.component_code)}</td>
                <td className="px-4 py-2.5 text-right font-mono tabular-nums">
                  {(Number(rt.rate_bps ?? 0) / 100).toFixed(2)}%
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
