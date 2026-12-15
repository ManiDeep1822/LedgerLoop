import { useQuery } from "@tanstack/react-query";
import { useNavigate, useSearchParams } from "react-router-dom";
import { ChevronLeft, ChevronRight, Search } from "lucide-react";
import { api } from "@/services/api";
import { cn, formatINR, formatLabel, formatShortDate } from "@/lib/format";
import { StatusBadge } from "@/components/shared/StatusBadge";
import { NewCaseDialog } from "./NewCaseDialog";

const STATUS_TABS = [
  { id: "all", label: "All" },
  { id: "open", label: "Open" },
  { id: "under_review", label: "Under review" },
  { id: "awaiting_information", label: "Awaiting info" },
  { id: "escalated", label: "Escalated" },
  { id: "resolved", label: "Resolved" },
];

const TYPES = [
  "rate_variance",
  "missing_grn",
  "possible_duplicate",
  "extra_charge",
  "tax_discrepancy",
  "deadline_risk",
];

export function ExceptionsQueuePage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();

  const status = searchParams.get("status") ?? "all";
  const vendorId = searchParams.get("vendor_id") ?? "all";
  const primaryType = searchParams.get("primary_type") ?? "all";
  const severity = searchParams.get("severity") ?? "all";
  const search = searchParams.get("search") ?? "";
  const sortBy = searchParams.get("sort_by") ?? "updated_at";
  const page = Number.parseInt(searchParams.get("page") ?? "1", 10) || 1;
  const pageSize = 15;

  const updateParam = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams);
    if (!value || value === "all") {
      next.delete(key);
    } else {
      next.set(key, value);
    }
    if (key !== "page") {
      next.delete("page");
    }
    setSearchParams(next);
  };

  const clearFilters = () => {
    setSearchParams(new URLSearchParams());
  };

  const queryParams = new URLSearchParams();
  if (status !== "all") queryParams.set("status", status);
  if (vendorId !== "all") queryParams.set("vendor_id", vendorId);
  if (primaryType !== "all") queryParams.set("primary_type", primaryType);
  if (severity !== "all") queryParams.set("severity", severity);
  if (search.trim()) queryParams.set("search", search.trim());
  queryParams.set("sort_by", sortBy);
  queryParams.set("page", String(page));
  queryParams.set("page_size", String(pageSize));

  const { data, isLoading, isError, error, refetch, isFetching } = useQuery({
    queryKey: ["exceptions", queryParams.toString()],
    queryFn: ({ signal }) => api.listExceptions(queryParams, signal),
    placeholderData: (prev) => prev,
  });

  const total = data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  const startIdx = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const endIdx = Math.min(total, page * pageSize);

  return (
    <div className="flex flex-col gap-4 lg:h-full lg:min-h-0">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Exceptions</h1>
          <p className="text-sm text-[#475569]">
            Review and resolve invoice, PO, and GRN discrepancies
          </p>
        </div>
        <NewCaseDialog
          vendors={data?.vendors ?? []}
          onCreated={(id) => navigate(`/exceptions/${id}`)}
        />
      </div>

      {/* Status tabs */}
      <div className="flex shrink-0 flex-wrap items-center gap-1 border-b border-[#E2E8F0]">
        {STATUS_TABS.map((tab) => {
          const active = status === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => updateParam("status", tab.id)}
              className={cn(
                "border-b-2 px-3 py-2 text-[13px] font-medium transition-colors",
                active
                  ? "border-[#0F766E] text-[#0F172A]"
                  : "border-transparent text-[#64748B] hover:text-[#0F172A]"
              )}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {/* Filter bar */}
      <div className="flex shrink-0 flex-wrap items-center gap-2.5">
        <div className="relative min-w-[220px] flex-1 sm:max-w-xs">
          <Search className="pointer-events-none absolute top-2.5 left-2.5 h-4 w-4 text-[#64748B]" />
          <input
            type="search"
            value={search}
            onChange={(e) => updateParam("search", e.target.value)}
            placeholder="Search case, vendor, invoice..."
            aria-label="Search exceptions"
            className="h-9 w-full rounded-md border border-[#E2E8F0] bg-white pr-3 pl-8 text-[13px] text-[#0F172A] placeholder:text-[#64748B] focus:border-[#0F766E] focus:outline-none"
          />
        </div>

        <select
          aria-label="Filter by vendor"
          value={vendorId}
          onChange={(e) => updateParam("vendor_id", e.target.value)}
          className="h-9 rounded-md border border-[#E2E8F0] bg-white px-2.5 text-[13px] text-[#0F172A]"
        >
          <option value="all">All vendors</option>
          {(data?.vendors ?? []).map((v) => (
            <option key={v.id} value={v.id}>
              {v.name}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by exception type"
          value={primaryType}
          onChange={(e) => updateParam("primary_type", e.target.value)}
          className="h-9 rounded-md border border-[#E2E8F0] bg-white px-2.5 text-[13px] text-[#0F172A]"
        >
          <option value="all">All types</option>
          {TYPES.map((t) => (
            <option key={t} value={t}>
              {formatLabel(t)}
            </option>
          ))}
        </select>

        <select
          aria-label="Filter by priority"
          value={severity}
          onChange={(e) => updateParam("severity", e.target.value)}
          className="h-9 rounded-md border border-[#E2E8F0] bg-white px-2.5 text-[13px] text-[#0F172A]"
        >
          <option value="all">All priorities</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>

        <select
          aria-label="Sort exceptions"
          value={sortBy}
          onChange={(e) => updateParam("sort_by", e.target.value)}
          className="h-9 rounded-md border border-[#E2E8F0] bg-white px-2.5 text-[13px] text-[#0F172A]"
        >
          <option value="updated_at">Sort: Last updated</option>
          <option value="total_paise">Sort: Amount (high-low)</option>
          <option value="severity">Sort: Priority</option>
          <option value="due_date">Sort: Due date</option>
        </select>

        {(status !== "all" ||
          vendorId !== "all" ||
          primaryType !== "all" ||
          severity !== "all" ||
          search !== "") && (
          <button
            type="button"
            onClick={clearFilters}
            className="h-9 rounded-md border border-[#E2E8F0] bg-white px-3 text-[13px] font-medium text-[#475569] hover:bg-[#F8FAFC]"
          >
            Clear filters
          </button>
        )}
      </div>

      {/* Error banner */}
      {isError && (
        <div className="flex items-center justify-between rounded-md border border-[#FECACA] bg-[#FEF2F2] px-4 py-3 text-sm text-[#B91C1C]">
          <span>{(error as Error)?.message || "Failed to load exceptions."}</span>
          <button
            type="button"
            onClick={() => refetch()}
            className="rounded border border-[#FECACA] bg-white px-3 py-1 text-xs font-medium text-[#B91C1C]"
          >
            Retry
          </button>
        </div>
      )}

      {/* Table container */}
      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        <div
          data-testid="exceptions-table-scroller"
          className="min-h-0 flex-1 overflow-auto"
        >
          <table className="w-full border-collapse text-left text-[13px]">
            <thead className="sticky top-0 z-10 bg-[#F8FAFC] shadow-[inset_0_-1px_0_#E2E8F0]">
              <tr className="text-xs font-medium text-[#64748B]">
                <th className="px-4 py-2.5">Case</th>
                <th className="px-4 py-2.5">Vendor</th>
                <th className="px-4 py-2.5">Invoice</th>
                <th className="px-4 py-2.5">Type</th>
                <th className="px-4 py-2.5 text-right">Amount</th>
                <th className="px-4 py-2.5 text-right">Variance</th>
                <th className="px-4 py-2.5">Priority</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Due date</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {isLoading ? (
                Array.from({ length: 6 }).map((_, i) => (
                  <tr key={i} className="h-12">
                    <td colSpan={9} className="px-4 py-3">
                      <div className="h-4 w-full animate-pulse rounded bg-[#F1F5F9]" />
                    </td>
                  </tr>
                ))
              ) : (data?.items ?? []).length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-sm text-[#64748B]">
                    No exception cases match the current filters.
                  </td>
                </tr>
              ) : (
                (data?.items ?? []).map((row) => (
                  <tr
                    key={row.id}
                    onClick={() => navigate(`/exceptions/${row.id}`)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") navigate(`/exceptions/${row.id}`);
                    }}
                    tabIndex={0}
                    className="h-12 cursor-pointer transition-colors hover:bg-[#F8FAFC] focus:bg-[#F1F5F9] focus:outline-none"
                  >
                    <td className="px-4 py-2.5 font-medium text-[#0F172A]">{row.id}</td>
                    <td className="px-4 py-2.5 text-[#0F172A]">{row.vendor_name}</td>
                    <td className="px-4 py-2.5 text-[#475569]">{row.invoice_number}</td>
                    <td className="px-4 py-2.5 text-[#475569]">
                      {formatLabel(row.primary_type)}
                    </td>
                    <td className="px-4 py-2.5 text-right font-medium text-[#0F172A] tabular-nums">
                      {formatINR(row.total_paise)}
                    </td>
                    <td className="px-4 py-2.5 text-right text-xs text-[#475569] tabular-nums">
                      {row.variance_display ?? "—"}
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusBadge value={row.severity} />
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusBadge value={row.status} />
                    </td>
                    <td className="px-4 py-2.5 text-[#64748B] tabular-nums">
                      {formatShortDate(row.due_date)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination footer */}
        <div className="flex shrink-0 items-center justify-between border-t border-[#E2E8F0] bg-[#F8FAFC] px-4 py-2.5 text-xs text-[#64748B]">
          <span>
            {startIdx}–{endIdx} of {total} {isFetching && !isLoading ? "· Refreshing..." : ""}
          </span>
          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => updateParam("page", String(page - 1))}
              className="inline-flex h-7 w-7 items-center justify-center rounded border border-[#E2E8F0] bg-white text-[#475569] hover:bg-[#F1F5F9] disabled:opacity-40"
              aria-label="Previous page"
            >
              <ChevronLeft className="h-4 w-4" />
            </button>
            <span className="px-2 font-medium text-[#0F172A] tabular-nums">
              {page} / {totalPages}
            </span>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => updateParam("page", String(page + 1))}
              className="inline-flex h-7 w-7 items-center justify-center rounded border border-[#E2E8F0] bg-white text-[#475569] hover:bg-[#F1F5F9] disabled:opacity-40"
              aria-label="Next page"
            >
              <ChevronRight className="h-4 w-4" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
