import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function ExecutiveDashboardPage() {
  const [fromDate, setFromDate] = useState("2026-04-01");
  const [toDate, setToDate] = useState("2027-03-31");
  const { data, isLoading } = useQuery({
    queryKey: ["exec-dashboard", fromDate, toDate],
    queryFn: ({ signal }) => api.getExecutiveDashboard(fromDate, toDate, signal),
  });

  const kpis = (data?.kpis ?? {}) as Record<string, number>;
  const trends = (data?.cash_trends ?? []) as Array<Record<string, unknown>>;
  const vendors = (data?.vendor_concentration ?? []) as Array<Record<string, unknown>>;
  const customers = (data?.customer_concentration ?? []) as Array<Record<string, unknown>>;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Executive Financial Dashboard
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Database-derived financial metrics from posted journals and subledgers.
          </p>
        </div>
        <div className="flex items-center gap-2 text-[13px]">
          <input
            type="date"
            value={fromDate}
            onChange={(e) => setFromDate(e.target.value)}
            className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1"
          />
          <span>to</span>
          <input
            type="date"
            value={toDate}
            onChange={(e) => setToDate(e.target.value)}
            className="rounded border border-[#CBD5E1] bg-white px-2.5 py-1"
          />
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {isLoading ? (
        <div className="text-[13px] text-[#64748B]">Loading financial dashboard...</div>
      ) : !data?.has_records ? (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-6 text-center text-[13px] text-[#64748B]">
          No posted financial records in this period yet. Post journals or invoices to populate live metrics.
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {[
              ["Revenue", formatINR(kpis.revenue_paise ?? 0), "/reports/profit-loss"],
              ["Expenses", formatINR(kpis.expenses_paise ?? 0), "/reports/profit-loss"],
              ["Net Profit", formatINR(kpis.net_profit_paise ?? 0), "/reports/profit-loss"],
              ["Cash Balance", formatINR(kpis.cash_balance_paise ?? 0), "/reports/cash-flow"],
              ["Open Payables", formatINR(kpis.outstanding_payables_paise ?? 0), "/payables"],
              ["Open Receivables", formatINR(kpis.outstanding_receivables_paise ?? 0), "/ar"],
              ["Pending Approvals", String(kpis.pending_approvals_count ?? 0), "/approvals"],
              ["Unmatched Bank Lines", String(kpis.unmatched_bank_lines_count ?? 0), "/reconciliation"],
            ].map(([label, val, to]) => (
              <Link
                key={label}
                to={to}
                className="rounded-lg border border-[#E2E8F0] bg-white p-3.5 hover:border-[#94A3B8]"
              >
                <div className="text-[11px] uppercase text-[#64748B]">{label}</div>
                <div className="mt-1 text-[18px] font-semibold tabular-nums text-[#0F172A]">
                  {val}
                </div>
              </Link>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-[13px] font-semibold text-[#0F172A]">Cash Flow Trends</div>
              {trends.length === 0 ? (
                <div className="mt-2 text-[12px] text-[#64748B]">No cash movements in period.</div>
              ) : (
                <div className="mt-2 space-y-1.5 text-[12px]">
                  {trends.map((t) => (
                    <div key={String(t.month)} className="flex justify-between tabular-nums">
                      <span>{String(t.month)}</span>
                      <span>
                        +{formatINR(Number(t.inflow_paise))} / -{formatINR(Number(t.outflow_paise))}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-[13px] font-semibold text-[#0F172A]">Top Vendor AP</div>
              {vendors.length === 0 ? (
                <div className="mt-2 text-[12px] text-[#64748B]">No open vendor payables.</div>
              ) : (
                <div className="mt-2 space-y-1.5 text-[12px]">
                  {vendors.map((v) => (
                    <div key={String(v.vendor_id)} className="flex justify-between tabular-nums">
                      <span>{String(v.vendor_name)}</span>
                      <span>{formatINR(Number(v.outstanding_paise))}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
            <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
              <div className="text-[13px] font-semibold text-[#0F172A]">Top Customer AR</div>
              {customers.length === 0 ? (
                <div className="mt-2 text-[12px] text-[#64748B]">No open customer receivables.</div>
              ) : (
                <div className="mt-2 space-y-1.5 text-[12px]">
                  {customers.map((c) => (
                    <div key={String(c.customer_id)} className="flex justify-between tabular-nums">
                      <span>{String(c.customer_name)}</span>
                      <span>{formatINR(Number(c.outstanding_paise))}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      )}
      </div>
    </div>
  );
}
