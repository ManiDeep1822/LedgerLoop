import { useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  BookOpen,
  Building2,
  CalendarRange,
  ClipboardCheck,
  Database,
  FileInput,
  FileSpreadsheet,
  FileText,
  FlaskConical,
  Landmark,
  Layers,
  LayoutGrid,
  LogOut,
  Menu,
  PackageCheck,
  Scale,
  Shield,
  Users,
  X,
} from "lucide-react";
import { api } from "@/services/api";
import { useAuth } from "@/app/AuthContext";
import { cn } from "@/lib/format";

const NAV_ITEMS = [
  { to: "/overview", label: "Overview", icon: LayoutGrid },
  { to: "/exceptions", label: "Exceptions", icon: FileSpreadsheet },
  { to: "/memory", label: "Memory", icon: Database },
  { to: "/activity", label: "Activity", icon: Activity },
];

const ERP_ITEMS = [
  { to: "/vendors", label: "Vendors", icon: Building2 },
  { to: "/procurement/purchase-orders", label: "Purchase Orders", icon: ClipboardCheck },
  { to: "/procurement/goods-receipts", label: "Goods Receipts", icon: PackageCheck },
  { to: "/invoices", label: "Invoices", icon: FileText },
  { to: "/inbox/documents", label: "Document Inbox", icon: FileInput },
];

const ACCOUNTING_ITEMS = [
  { to: "/accounting", label: "Accounting Hub", icon: Landmark },
  { to: "/accounting/accounts", label: "Chart of Accounts", icon: Layers },
  { to: "/accounting/journals", label: "Journals", icon: BookOpen },
  { to: "/accounting/periods", label: "Fiscal Periods", icon: CalendarRange },
  { to: "/accounting/ledger", label: "General Ledger", icon: FileSpreadsheet },
  { to: "/reports/trial-balance", label: "Trial Balance", icon: Scale },
];

const TAX_ITEMS = [
  { to: "/tax", label: "Tax Hub", icon: Shield },
  { to: "/tax/gst", label: "GST Calculator", icon: FileText },
  { to: "/tax/tds", label: "TDS Calculator", icon: FileSpreadsheet },
  { to: "/tax/itc", label: "ITC Register", icon: ClipboardCheck },
  { to: "/tax/reconciliation", label: "GSTR-2B Recon", icon: Database },
  { to: "/tax/rules", label: "Tax Rules", icon: Layers },
  { to: "/reports/gst", label: "GST Report", icon: FileText },
  { to: "/reports/tds", label: "TDS Report", icon: FileText },
];

const AP_PAYMENTS_ITEMS = [
  { to: "/approvals", label: "Approvals Inbox", icon: ClipboardCheck },
  { to: "/settings/approval-workflows", label: "Approval Policies", icon: Shield },
  { to: "/payables", label: "Payables Subledger", icon: FileSpreadsheet },
  { to: "/payables/aging", label: "AP Aging", icon: CalendarRange },
  { to: "/payments", label: "Payment Batches", icon: Landmark },
  { to: "/reports/accounts-payable", label: "AP & GL Recon", icon: Scale },
];

const AR_BANKING_ITEMS = [
  { to: "/customers", label: "Customers", icon: Users },
  { to: "/ar", label: "AR Subledger", icon: FileSpreadsheet },
  { to: "/ar/invoices", label: "AR Invoices", icon: FileText },
  { to: "/ar/receipts", label: "Receipts", icon: ClipboardCheck },
  { to: "/ar/aging", label: "AR Aging", icon: CalendarRange },
  { to: "/banking/accounts", label: "Bank Accounts", icon: Landmark },
  { to: "/banking/statements", label: "Bank Statements", icon: BookOpen },
  { to: "/reconciliation", label: "Bank Reconciliation", icon: Scale },
  { to: "/reports/accounts-receivable", label: "AR & Recon Report", icon: FileText },
];

const INTELLIGENCE_REPORT_ITEMS = [
  { to: "/dashboard", label: "Executive Dashboard", icon: Landmark },
  { to: "/reports", label: "Financial Reports", icon: FileSpreadsheet },
  { to: "/reports/balance-sheet", label: "Balance Sheet", icon: Scale },
  { to: "/reports/profit-loss", label: "Profit & Loss", icon: FileText },
  { to: "/reports/cash-flow", label: "Cash Flow", icon: CalendarRange },
  { to: "/reports/financial-ratios", label: "Financial Ratios", icon: Layers },
  { to: "/intelligence", label: "Intelligence Hub", icon: Shield },
  { to: "/intelligence/assistant", label: "Financial Assistant", icon: BookOpen },
  { to: "/intelligence/anomalies", label: "Anomalies", icon: ClipboardCheck },
];

const EVAL_ITEMS = [{ to: "/learning-lab", label: "Learning Lab", icon: FlaskConical }];

const SETTINGS_ITEMS = [
  { to: "/settings/team", label: "Team & Roles", icon: Users },
  { to: "/settings/security", label: "Security & MFA", icon: Shield },
];

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { auth, clearAuth } = useAuth();

  const { data: statusData } = useQuery({
    queryKey: ["system-status"],
    queryFn: ({ signal }) => api.getSystemStatus(signal),
    refetchInterval: 30000,
  });

  const breadcrumb = (() => {
    if (location.pathname.startsWith("/exceptions/")) {
      return `Exceptions / ${location.pathname.replace("/exceptions/", "")}`;
    }
    if (location.pathname.startsWith("/exceptions")) return "Accounts payable / Exceptions";
    if (location.pathname.startsWith("/overview")) return "Workspace / Overview";
    if (location.pathname.startsWith("/memory")) return "Workspace / Memory Explorer";
    if (location.pathname.startsWith("/activity")) return "Workspace / Learning Activity";
    if (location.pathname.startsWith("/learning-lab")) return "Evaluation / Learning Lab";
    if (location.pathname.startsWith("/settings/team")) return "Settings / Team & Roles";
    if (location.pathname.startsWith("/settings/security")) return "Settings / Security & MFA";
    if (location.pathname.startsWith("/vendors")) return "Master Data / Vendors";
    if (location.pathname.startsWith("/procurement/purchase-orders"))
      return "Procurement / Purchase Orders";
    if (location.pathname.startsWith("/procurement/goods-receipts"))
      return "Procurement / Goods Receipts";
    if (location.pathname.startsWith("/invoices")) return "Accounts Payable / Invoices";
    if (location.pathname.startsWith("/inbox/documents")) return "Ingestion / Document Inbox";
    if (location.pathname.startsWith("/accounting/accounts")) return "Accounting / Chart of Accounts";
    if (location.pathname.startsWith("/accounting/journals/"))
      return `Accounting / Journals / ${location.pathname.replace("/accounting/journals/", "")}`;
    if (location.pathname.startsWith("/accounting/journals")) return "Accounting / Journals";
    if (location.pathname.startsWith("/accounting/periods")) return "Accounting / Fiscal Periods";
    if (location.pathname.startsWith("/accounting/ledger")) return "Accounting / General Ledger";
    if (location.pathname.startsWith("/accounting")) return "Accounting / Overview";
    if (location.pathname.startsWith("/reports/trial-balance")) return "Reports / Trial Balance";
    if (location.pathname.startsWith("/reports/gst")) return "Reports / GST Purchase Register";
    if (location.pathname.startsWith("/reports/tds")) return "Reports / TDS Deduction Register";
    if (location.pathname.startsWith("/tax/gst")) return "Tax & Compliance / GST Engine";
    if (location.pathname.startsWith("/tax/tds")) return "Tax & Compliance / TDS Engine";
    if (location.pathname.startsWith("/tax/itc")) return "Tax & Compliance / ITC Register";
    if (location.pathname.startsWith("/tax/reconciliation")) return "Tax & Compliance / GSTR-2B Recon";
    if (location.pathname.startsWith("/tax/rules/")) return "Tax & Compliance / Rule Detail";
    if (location.pathname.startsWith("/tax/rules")) return "Tax & Compliance / Tax Rules";
    if (location.pathname.startsWith("/tax")) return "Tax & Compliance / Hub";
    if (location.pathname.startsWith("/approvals/")) return "Approvals / Review";
    if (location.pathname.startsWith("/approvals")) return "Approvals / Inbox";
    if (location.pathname.startsWith("/customers")) return "Receivables / Customers";
    if (location.pathname.startsWith("/ar")) return "Receivables / Accounts Receivable";
    if (location.pathname.startsWith("/banking")) return "Banking / Accounts & Statements";
    if (location.pathname.startsWith("/reconciliation")) return "Banking / Reconciliation";
    if (location.pathname.startsWith("/reports/accounts-receivable")) return "Reports / AR & Recon";
    if (location.pathname.startsWith("/dashboard")) return "Executive / Financial Dashboard";
    if (location.pathname.startsWith("/reports")) return "Reports / Financial Statements";
    if (location.pathname.startsWith("/intelligence")) return "Hindsight / Intelligence";
    if (location.pathname.startsWith("/settings/approval-workflows"))
      return "Settings / Approval Workflows";
    if (location.pathname.startsWith("/payables/aging")) return "Accounts Payable / Aging";
    if (location.pathname.startsWith("/payables/")) return "Accounts Payable / Payable Detail";
    if (location.pathname.startsWith("/payables")) return "Accounts Payable / Subledger";
    if (location.pathname.includes("/statement")) return "Vendors / Statement";
    if (location.pathname.startsWith("/payments/new")) return "Payments / New Batch";
    if (location.pathname.startsWith("/payments/")) return "Payments / Batch Detail";
    if (location.pathname.startsWith("/payments")) return "Payments / Batches";
    if (location.pathname.startsWith("/reports/accounts-payable"))
      return "Reports / Accounts Payable";
    return "Workspace";
  })();

  const memoryState = statusData?.memory?.status ?? "checking";
  const modelState = statusData?.model?.status ?? "checking";

  const handleSwitchOrg = async (orgId: string) => {
    await api.switchOrg(orgId);
    await queryClient.invalidateQueries();
    navigate("/exceptions");
  };

  const handleLogout = async () => {
    try {
      await api.logout();
    } finally {
      clearAuth();
      navigate("/login", { replace: true });
    }
  };

  const initials = (auth?.user.full_name ?? "LL")
    .split(" ")
    .map((p) => p[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between border-r border-[#E2E8F0] bg-white">
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="flex h-14 items-center gap-2.5 border-b border-[#E2E8F0] px-4">
          <svg
            width="22"
            height="22"
            viewBox="0 0 24 24"
            fill="none"
            aria-hidden="true"
            className="shrink-0 text-[#0F766E]"
          >
            <rect
              x="3"
              y="4"
              width="12"
              height="16"
              rx="2"
              stroke="currentColor"
              strokeWidth="2"
            />
            <path
              d="M15 9h4a2 2 0 0 1 2 2v5a4 4 0 0 1-4 4H9"
              stroke="currentColor"
              strokeWidth="2"
            />
          </svg>
          <div className="min-w-0 flex-1">
            <div className="text-sm font-semibold tracking-tight text-[#0F172A]">
              LedgerLoop
            </div>
            {(auth?.memberships.length ?? 0) > 1 ? (
              <select
                aria-label="Switch organization"
                value={auth?.active_organization.id ?? ""}
                onChange={(e) => handleSwitchOrg(e.target.value)}
                className="mt-0.5 w-full truncate rounded border border-[#E2E8F0] bg-[#F8FAFC] px-1 py-0.5 text-[11px] text-[#475569]"
              >
                {auth?.memberships.map((m) => (
                  <option key={m.org_id} value={m.org_id}>
                    {m.org_name}
                  </option>
                ))}
              </select>
            ) : (
              <div className="truncate text-[11px] text-[#64748B]">
                {auth?.active_organization.name ?? "Workspace"}
              </div>
            )}
          </div>
        </div>

        <nav className="space-y-1 p-3" aria-label="Primary navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                    isActive
                      ? "bg-[#F1F5F9] text-[#0F172A]"
                      : "text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0 text-[#64748B]" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}

          <div className="pt-4 pb-1 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Procurement &amp; AP
          </div>
          {ERP_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                    isActive
                      ? "bg-[#F1F5F9] text-[#0F172A]"
                      : "text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0 text-[#64748B]" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}

          <div className="pt-4 pb-1 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Accounting &amp; GL
          </div>
          {ACCOUNTING_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/accounting"}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                    isActive
                      ? "bg-[#F1F5F9] text-[#0F172A]"
                      : "text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0 text-[#64748B]" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}

          <div className="pt-4 pb-1 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Tax &amp; Compliance
          </div>
          {TAX_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/tax"}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                    isActive
                      ? "bg-[#F1F5F9] text-[#0F172A]"
                      : "text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0 text-[#64748B]" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}

          <div className="pt-4 pb-1 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Approvals &amp; Payments
          </div>
          {AP_PAYMENTS_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/payables" || item.to === "/payments" || item.to === "/approvals"}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                    isActive
                      ? "bg-[#F1F5F9] text-[#0F172A]"
                      : "text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0 text-[#64748B]" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}

          <div className="pt-4 pb-1 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Receivables &amp; Banking
          </div>
          {AR_BANKING_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={
                  item.to === "/ar" ||
                  item.to === "/customers" ||
                  item.to === "/banking/accounts" ||
                  item.to === "/banking/statements" ||
                  item.to === "/reconciliation"
                }
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                    isActive
                      ? "bg-[#F1F5F9] text-[#0F172A]"
                      : "text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0 text-[#64748B]" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}

          <div className="pt-4 pb-1 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Reports &amp; Intelligence
          </div>
          {INTELLIGENCE_REPORT_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/reports" || item.to === "/intelligence"}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                    isActive
                      ? "bg-[#F1F5F9] text-[#0F172A]"
                      : "text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0 text-[#64748B]" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}

          <div className="pt-4 pb-1 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Evaluation
          </div>
          {EVAL_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                    isActive
                      ? "bg-[#F1F5F9] text-[#0F172A]"
                      : "text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0 text-[#64748B]" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}

          <div className="pt-4 pb-1 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
            Settings
          </div>
          {SETTINGS_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setMobileOpen(false)}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-[13px] font-medium transition-colors",
                    isActive
                      ? "bg-[#F1F5F9] text-[#0F172A]"
                      : "text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]"
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0 text-[#64748B]" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
      </div>

      <div className="border-t border-[#E2E8F0] p-3 text-xs">
        <div className="space-y-1.5 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-2.5">
          <div className="flex items-center justify-between">
            <span className="text-[#64748B]">Hindsight</span>
            <span
              className={cn(
                "font-medium",
                memoryState === "configured" ? "text-[#166534]" : "text-[#92400E]"
              )}
            >
              {memoryState}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-[#64748B]">Model</span>
            <span
              className={cn(
                "font-medium",
                modelState === "configured" ? "text-[#166534]" : "text-[#92400E]"
              )}
            >
              {modelState}
            </span>
          </div>
        </div>

        <div className="mt-2.5 flex items-center justify-between gap-2 px-1">
          <div className="flex min-w-0 items-center gap-2">
            <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-[#0F766E] text-[11px] font-semibold text-white">
              {initials}
            </span>
            <div className="min-w-0">
              <div className="truncate font-medium text-[#0F172A]">
                {auth?.user.full_name ?? "User"}
              </div>
              <div className="truncate text-[11px] text-[#64748B]">
                {auth?.active_organization.role ?? "Member"}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={handleLogout}
            title="Sign out"
            aria-label="Sign out"
            className="rounded p-1 text-[#64748B] hover:bg-[#F1F5F9] hover:text-[#0F172A]"
          >
            <LogOut className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#F8FAFC] text-[#0F172A] lg:h-screen lg:overflow-hidden">
      <aside className="hidden w-[232px] shrink-0 lg:block">{sidebarContent}</aside>

      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-[#0F172A]/30"
            onClick={() => setMobileOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 w-[232px] bg-white">{sidebarContent}</aside>
        </div>
      )}

      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center justify-between border-b border-[#E2E8F0] bg-white px-4 lg:px-6">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(!mobileOpen)}
              className="inline-flex h-9 w-9 items-center justify-center rounded-md border border-[#E2E8F0] text-[#475569] hover:bg-[#F8FAFC] lg:hidden"
              aria-label="Toggle navigation"
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
            <span className="truncate text-[13px] font-medium text-[#475569]">
              {breadcrumb}
            </span>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <span className="hidden rounded border border-[#E2E8F0] bg-[#F8FAFC] px-2 py-0.5 text-[11px] font-medium whitespace-nowrap text-[#64748B] sm:inline-block">
              {auth?.active_organization.role ?? "Workspace"}
            </span>
            <span
              className={cn(
                "rounded border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap",
                statusData?.database?.status === "online"
                  ? "border-[#BBF7D0] bg-[#F0FDF4] text-[#166534]"
                  : "border-[#FECACA] bg-[#FEF2F2] text-[#B91C1C]"
              )}
            >
              {statusData?.database?.status === "online" ? "System online" : "Checking"}
            </span>
          </div>
        </header>

        <main className="flex min-h-0 flex-1 flex-col p-4 lg:overflow-y-auto lg:p-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
