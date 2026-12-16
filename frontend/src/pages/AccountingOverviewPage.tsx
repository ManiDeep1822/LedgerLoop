import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { BookOpen, CalendarRange, FileSpreadsheet, Layers, Scale } from "lucide-react";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function AccountingOverviewPage() {
  const { data: accountsData } = useQuery({
    queryKey: ["accounting", "accounts"],
    queryFn: ({ signal }) => api.listAccounts({}, signal),
  });
  const { data: periodsData } = useQuery({
    queryKey: ["accounting", "periods"],
    queryFn: ({ signal }) => api.listPeriods(undefined, signal),
  });
  const { data: journalsData } = useQuery({
    queryKey: ["accounting", "journals"],
    queryFn: ({ signal }) => api.listJournals({ page: 1, page_size: 10 }, signal),
  });
  const { data: tbData } = useQuery({
    queryKey: ["accounting", "trial-balance"],
    queryFn: ({ signal }) => api.getTrialBalance({}, signal),
  });

  const accounts = accountsData?.items ?? [];
  const periods = periodsData?.items ?? [];
  const journals = journalsData?.items ?? [];
  const openPeriods = periods.filter((p) => p.status === "open").length;
  const postedCount = journals.filter((j) => j.status === "posted" || j.status === "reversed").length;
  const draftCount = journals.filter((j) => j.status === "draft").length;
  const tbBalanced = (tbData?.is_balanced as boolean | undefined) ?? true;
  const totalClosingDebit = Number(tbData?.total_closing_debit_paise ?? 0);
  const totalClosingCredit = Number(tbData?.total_closing_credit_paise ?? 0);

  const cards = [
    {
      title: "Chart of Accounts",
      value: `${accounts.length} accounts`,
      sub: `${accounts.filter((a) => a.is_postable).length} postable`,
      to: "/accounting/accounts",
      icon: Layers,
    },
    {
      title: "Accounting Periods",
      value: `${openPeriods} open`,
      sub: `${periods.length} total periods`,
      to: "/accounting/periods",
      icon: CalendarRange,
    },
    {
      title: "Journal Entries",
      value: `${journalsData?.total ?? 0} journals`,
      sub: `${postedCount} posted · ${draftCount} draft`,
      to: "/accounting/journals",
      icon: BookOpen,
    },
    {
      title: "Trial Balance",
      value: tbBalanced ? "Balanced" : "Out of balance",
      sub: `${formatINR(totalClosingDebit)} DR / ${formatINR(totalClosingCredit)} CR`,
      to: "/reports/trial-balance",
      icon: Scale,
    },
  ];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Double-Entry Accounting Engine
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Deterministic general ledger, fiscal period controls, and immutable posted journals.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/accounting/journals"
            className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[#0D9488]"
          >
            New Journal Entry
          </Link>
          <Link
            to="/accounting/ledger"
            className="inline-flex items-center gap-1.5 rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
          >
            <FileSpreadsheet className="h-3.5 w-3.5 text-[#64748B]" />
            General Ledger
          </Link>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map((c) => {
          const Icon = c.icon;
          return (
            <Link
              key={c.to}
              to={c.to}
              className="rounded-lg border border-[#E2E8F0] bg-white p-4 transition-colors hover:border-[#CBD5E1]"
            >
              <div className="flex items-center justify-between">
                <span className="text-[12px] font-medium text-[#64748B]">{c.title}</span>
                <Icon className="h-4 w-4 text-[#64748B]" />
              </div>
              <div className="mt-2 text-[20px] font-semibold text-[#0F172A] tabular-nums">
                {c.value}
              </div>
              <div className="mt-1 text-[12px] text-[#64748B] tabular-nums">{c.sub}</div>
            </Link>
          );
        })}
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white">
        <div className="flex items-center justify-between border-b border-[#E2E8F0] px-4 py-3">
          <h2 className="text-[14px] font-semibold text-[#0F172A]">Recent Journals</h2>
          <Link
            to="/accounting/journals"
            className="text-[12px] font-medium text-[#0F766E] hover:underline"
          >
            View all journals
          </Link>
        </div>
        {journals.length === 0 ? (
          <div className="px-4 py-8 text-center text-[13px] text-[#64748B]">
            No journals recorded yet. Create a fiscal year and post your first journal entry.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-[13px]">
              <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
                <tr>
                  <th className="px-4 py-2.5">Number</th>
                  <th className="px-4 py-2.5">Date</th>
                  <th className="px-4 py-2.5">Description</th>
                  <th className="px-4 py-2.5 text-right">Amount</th>
                  <th className="px-4 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {journals.map((j) => (
                  <tr key={String(j.id)} className="hover:bg-[#F8FAFC]">
                    <td className="px-4 py-2.5 font-mono text-[12px] font-medium text-[#0F766E]">
                      <Link to={`/accounting/journals/${String(j.id)}`} className="hover:underline">
                        {String(j.journal_number)}
                      </Link>
                    </td>
                    <td className="px-4 py-2.5 text-[#475569] tabular-nums">
                      {String(j.transaction_date)}
                    </td>
                    <td className="px-4 py-2.5 text-[#0F172A]">{String(j.description)}</td>
                    <td className="px-4 py-2.5 text-right font-mono tabular-nums text-[#0F172A]">
                      {formatINR(Number(j.total_functional_debit_paise ?? 0))}
                    </td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`inline-flex rounded px-2 py-0.5 text-[11px] font-medium ${
                          j.status === "posted"
                            ? "bg-emerald-50 text-emerald-700"
                            : j.status === "reversed"
                              ? "bg-amber-50 text-amber-700"
                              : "bg-slate-100 text-slate-700"
                        }`}
                      >
                        {String(j.status)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      </div>
    </div>
  );
}
