import { useQuery } from "@tanstack/react-query";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function FinancialRatiosPage() {
  const { data, isLoading } = useQuery({
    queryKey: ["financial-ratios"],
    queryFn: ({ signal }) => api.getFinancialRatios("2026-12-16", "2026-04-01", "2026-12-16", signal),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading ratios...</div>;
  const keys: Array<[string, string, string]> = [
    ["current_ratio", "Current Ratio", "x"],
    ["quick_ratio", "Quick Ratio", "x"],
    ["gross_profit_margin_pct", "Gross Profit Margin", "%"],
    ["net_profit_margin_pct", "Net Profit Margin", "%"],
    ["dso_days", "Days Sales Outstanding (DSO)", " days"],
    ["dpo_days", "Days Payable Outstanding (DPO)", " days"],
  ];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
          Financial Ratios
        </h1>
        <p className="mt-0.5 text-[13px] text-[#64748B]">
          Working Capital: {formatINR(Number(data?.working_capital_paise ?? 0))} · Ratios return
          unavailable when denominators are zero.
        </p>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {keys.map(([k, label, unit]) => {
          const item = (data?.[k] ?? {}) as Record<string, unknown>;
          return (
            <div key={k} className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-[12px] font-medium text-[#64748B]">{label}</div>
              <div className="mt-1 text-[20px] font-semibold tabular-nums text-[#0F172A]">
                {item.status === "available" ? `${String(item.value)}${unit}` : "Unavailable"}
              </div>
              <div className="mt-1 text-[11px] text-[#64748B]">{String(item.formula ?? "")}</div>
            </div>
          );
        })}
      </div>
      </div>
    </div>
  );
}
