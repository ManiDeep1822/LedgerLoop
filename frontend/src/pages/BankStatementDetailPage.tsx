import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function BankStatementDetailPage() {
  const { id = "" } = useParams();
  const { data, isLoading } = useQuery({
    queryKey: ["bank-statement", id],
    queryFn: ({ signal }) => api.getBankStatement(id, signal),
    enabled: Boolean(id),
  });

  if (isLoading) return <div className="p-6 text-[13px] text-[#64748B]">Loading statement...</div>;
  const stmt = (data?.statement ?? {}) as Record<string, unknown>;
  const lines = (data?.lines ?? []) as Array<Record<string, unknown>>;

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-[20px] font-semibold text-[#0F172A]">
          {String(stmt.filename ?? "Statement")}
        </h1>
        <p className="text-[12px] text-[#64748B]">
          Status: {String(stmt.status)} · {String(stmt.validation_notes ?? "")}
        </p>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="overflow-x-auto rounded-lg border border-[#E2E8F0] bg-white">
        <table className="w-full text-left text-[13px]">
          <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase text-[#64748B]">
            <tr>
              <th className="px-3 py-2.5">#</th>
              <th className="px-3 py-2.5">Date</th>
              <th className="px-3 py-2.5">Description</th>
              <th className="px-3 py-2.5">UTR / Ref</th>
              <th className="px-3 py-2.5 text-right">Debit</th>
              <th className="px-3 py-2.5 text-right">Credit</th>
              <th className="px-3 py-2.5">Recon Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[#E2E8F0]">
            {lines.map((ln) => (
              <tr key={String(ln.id)}>
                <td className="px-3 py-2 tabular-nums">{String(ln.line_number)}</td>
                <td className="px-3 py-2">{String(ln.txn_date)}</td>
                <td className="px-3 py-2">{String(ln.description)}</td>
                <td className="px-3 py-2 font-mono text-[12px]">
                  {String(ln.utr || ln.reference || "—")}
                </td>
                <td className="px-3 py-2 text-right tabular-nums">
                  {Number(ln.debit_paise) > 0 ? formatINR(Number(ln.debit_paise)) : "—"}
                </td>
                <td className="px-3 py-2 text-right tabular-nums">
                  {Number(ln.credit_paise) > 0 ? formatINR(Number(ln.credit_paise)) : "—"}
                </td>
                <td className="px-3 py-2">{String(ln.recon_status)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </div>
    </div>
  );
}
