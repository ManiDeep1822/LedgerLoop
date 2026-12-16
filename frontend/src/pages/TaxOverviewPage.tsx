import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "@/services/api";
import { formatINR } from "@/lib/format";

export function TaxOverviewPage() {
  const qc = useQueryClient();
  const [locationName, setLocationName] = useState("Mumbai HQ");
  const [gstin, setGstin] = useState("");
  const [tan, setTan] = useState("");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: overview } = useQuery({
    queryKey: ["tax", "overview"],
    queryFn: ({ signal }) => api.getTaxOverview(signal),
  });
  const { data: regsData } = useQuery({
    queryKey: ["tax", "registrations"],
    queryFn: ({ signal }) => api.listTaxRegistrations(signal),
  });

  const addRegMut = useMutation({
    mutationFn: () =>
      api.createTaxRegistration({
        location_name: locationName,
        gstin,
        tan,
        is_primary: (regsData?.items.length ?? 0) === 0,
      }),
    onSuccess: () => {
      setErrorMsg(null);
      setGstin("");
      setTan("");
      qc.invalidateQueries({ queryKey: ["tax"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const regs = regsData?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Indian Tax &amp; Compliance Engine
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Versioned GST (CGST/SGST/UTGST/IGST, RCM, Sec 17(5) ITC) and TDS (IT Act 1961 &amp; 2025 Sec 393).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/tax/gst"
            className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[#0D9488]"
          >
            GST Calculator
          </Link>
          <Link
            to="/tax/tds"
            className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
          >
            TDS Calculator
          </Link>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <div className="rounded-md border border-amber-200 bg-amber-50 px-4 py-2.5 text-[12px] text-amber-900">
        Statutory Disclaimer: All tax computations and registers are internal compliance tools. Qualified Chartered Accountant validation is required before filing GSTR-3B, Form 140/144, or Form 26Q.
      </div>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-[12px] text-[#64748B]">Active Rule Versions</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums text-[#0F172A]">
            {String(overview?.active_rule_count ?? 0)}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-[12px] text-[#64748B]">Eligible / Potential ITC</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums text-[#0F766E]">
            {formatINR(Number(overview?.total_eligible_itc_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-[12px] text-[#64748B]">TDS Deducted</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums text-[#0F172A]">
            {formatINR(Number(overview?.total_tds_deducted_paise ?? 0))}
          </div>
        </div>
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <div className="text-[12px] text-[#64748B]">RCM Output Liability</div>
          <div className="mt-1 text-[20px] font-semibold tabular-nums text-[#0F172A]">
            {formatINR(Number(overview?.total_rcm_liability_paise ?? 0))}
          </div>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <h2 className="text-[14px] font-semibold text-[#0F172A]">
            Organization GST Registrations ({regs.length})
          </h2>
          {errorMsg && (
            <div className="mt-2 rounded border border-red-200 bg-red-50 px-3 py-1.5 text-[12px] text-red-700">
              {errorMsg}
            </div>
          )}
          <div className="mt-3 space-y-2">
            {regs.map((r) => (
              <div
                key={String(r.id)}
                className="flex items-center justify-between rounded border border-[#E2E8F0] px-3 py-2 text-[13px]"
              >
                <div>
                  <div className="font-medium text-[#0F172A]">{String(r.location_name)}</div>
                  <div className="font-mono text-[12px] text-[#475569]">{String(r.gstin)}</div>
                </div>
                <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-700">
                  State {String(r.state_code)}
                </span>
              </div>
            ))}
          </div>
          <div className="mt-4 grid gap-2 sm:grid-cols-3">
            <input
              value={locationName}
              onChange={(e) => setLocationName(e.target.value)}
              placeholder="Location name"
              className="rounded-md border border-[#E2E8F0] px-2.5 py-1.5 text-[13px]"
            />
            <input
              value={gstin}
              onChange={(e) => setGstin(e.target.value.toUpperCase())}
              placeholder="15-char GSTIN"
              className="rounded-md border border-[#E2E8F0] px-2.5 py-1.5 font-mono text-[13px]"
            />
            <button
              type="button"
              onClick={() => addRegMut.mutate()}
              disabled={gstin.trim().length !== 15 || addRegMut.isPending}
              className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
            >
              Add GSTIN
            </button>
          </div>
        </div>

        <div className="rounded-lg border border-[#E2E8F0] bg-white p-4 space-y-2">
          <h2 className="text-[14px] font-semibold text-[#0F172A]">Compliance Workspaces</h2>
          <div className="grid gap-2 sm:grid-cols-2 text-[13px]">
            <Link to="/tax/rules" className="rounded border border-[#E2E8F0] p-3 hover:bg-[#F8FAFC]">
              <div className="font-medium text-[#0F172A]">Versioned Tax Rules</div>
              <div className="text-[12px] text-[#64748B]">1961 vs 2025 Sec 393 &amp; HSN/SAC</div>
            </Link>
            <Link to="/tax/itc" className="rounded border border-[#E2E8F0] p-3 hover:bg-[#F8FAFC]">
              <div className="font-medium text-[#0F172A]">ITC Eligibility Register</div>
              <div className="text-[12px] text-[#64748B]">Sec 17(5) blocked, reversals &amp; claims</div>
            </Link>
            <Link to="/tax/reconciliation" className="rounded border border-[#E2E8F0] p-3 hover:bg-[#F8FAFC]">
              <div className="font-medium text-[#0F172A]">GSTR-2B Reconciliation</div>
              <div className="text-[12px] text-[#64748B]">CSV import &amp; mismatch detection</div>
            </Link>
            <Link to="/reports/tds" className="rounded border border-[#E2E8F0] p-3 hover:bg-[#F8FAFC]">
              <div className="font-medium text-[#0F172A]">TDS Deduction Register</div>
              <div className="text-[12px] text-[#64748B]">Form 140 / 26Q &amp; CSV export</div>
            </Link>
          </div>
        </div>
      </div>
      </div>
    </div>
  );
}
