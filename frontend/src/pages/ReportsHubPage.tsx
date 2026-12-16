import { Link } from "react-router-dom";

const REPORT_LINKS = [
  { to: "/reports/balance-sheet", title: "Balance Sheet", desc: "Assets = Liabilities + Equity with comparative dates and drill-down." },
  { to: "/reports/profit-loss", title: "Profit & Loss", desc: "Revenue, direct costs, operating expenses, and net profit/loss." },
  { to: "/reports/cash-flow", title: "Cash Flow Statement", desc: "Direct-method operating, investing, and financing cash flows." },
  { to: "/reports/financial-ratios", title: "Financial Ratios", desc: "Current, quick, working capital, margins, DSO, and DPO." },
  { to: "/reports/trial-balance", title: "Trial Balance", desc: "Database-derived debit and credit balances across all accounts." },
  { to: "/reports/accounts-payable", title: "AP & GL Reconciliation", desc: "Vendor payables reconciled against GL 2100." },
  { to: "/reports/accounts-receivable", title: "AR & Recon Report", desc: "Customer receivables reconciled against GL 1200 and bank statements." },
  { to: "/reports/gst", title: "GST Purchase Register", desc: "Versioned GST input tax and RCM summary." },
  { to: "/reports/tds", title: "TDS Deduction Register", desc: "Section 194C/194J and IT Act 2025 Section 393 deductions." },
];

export function ReportsHubPage() {
  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
          Financial &amp; Compliance Reports
        </h1>
        <p className="mt-0.5 text-[13px] text-[#64748B]">
          All reports are deterministically derived from posted journal entries and verified subledgers.
        </p>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        {REPORT_LINKS.map((r) => (
          <Link
            key={r.to}
            to={r.to}
            className="rounded-lg border border-[#E2E8F0] bg-white p-4 hover:border-[#2563EB]"
          >
            <div className="text-[14px] font-semibold text-[#0F172A]">{r.title}</div>
            <div className="mt-1 text-[12px] text-[#64748B]">{r.desc}</div>
          </Link>
        ))}
      </div>
      </div>
    </div>
  );
}
