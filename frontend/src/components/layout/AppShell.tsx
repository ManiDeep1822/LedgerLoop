import { useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  Database,
  FileSpreadsheet,
  FlaskConical,
  LayoutGrid,
  Menu,
  X,
} from "lucide-react";
import { api } from "@/services/api";
import { cn } from "@/lib/format";

const NAV_ITEMS = [
  { to: "/overview", label: "Overview", icon: LayoutGrid },
  { to: "/exceptions", label: "Exceptions", icon: FileSpreadsheet },
  { to: "/memory", label: "Memory", icon: Database },
  { to: "/activity", label: "Activity", icon: Activity },
];

const EVAL_ITEMS = [
  { to: "/learning-lab", label: "Learning Lab", icon: FlaskConical },
];

export function AppShell() {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();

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
    return "Workspace";
  })();

  const memoryState = statusData?.memory?.status ?? "checking";
  const modelState = statusData?.model?.status ?? "checking";

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between border-r border-[#E2E8F0] bg-white">
      <div>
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
          <div className="min-w-0">
            <div className="text-sm font-semibold tracking-tight text-[#0F172A]">
              LedgerLoop
            </div>
            <div className="truncate text-[11px] text-[#64748B]">Acme Distribution</div>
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
        <div className="mt-2.5 flex items-center gap-2 px-1">
          <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[#0F766E] text-[11px] font-semibold text-white">
            PN
          </span>
          <div className="min-w-0">
            <div className="truncate font-medium text-[#0F172A]">Priya Nair</div>
            <div className="truncate text-[11px] text-[#64748B]">Demo reviewer</div>
          </div>
        </div>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-[#F8FAFC] text-[#0F172A] lg:h-screen lg:overflow-hidden">
      {/* Desktop sidebar (232px) */}
      <aside className="hidden w-[232px] shrink-0 lg:block">{sidebarContent}</aside>

      {/* Mobile drawer */}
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
        {/* 56px Top bar */}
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
              Synthetic Demo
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
