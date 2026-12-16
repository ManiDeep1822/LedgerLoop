import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/services/api";
import { useAuth } from "@/app/AuthContext";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function VendorDetailPage() {
  const { id = "" } = useParams();
  const { auth } = useAuth();
  const queryClient = useQueryClient();

  const [acct, setAcct] = useState("");
  const [ifsc, setIfsc] = useState("");
  const [beneficiary, setBeneficiary] = useState("");

  const { data, isLoading } = useQuery({
    queryKey: ["vendor", id],
    queryFn: ({ signal }) => api.getVendor(id, signal),
    enabled: Boolean(id),
  });

  const bankReqMutation = useMutation({
    mutationFn: () =>
      api.requestBankChange(id, {
        bank_account_number: acct.trim(),
        bank_ifsc: ifsc.trim(),
        beneficiary_name: beneficiary.trim(),
      }),
    onSuccess: () => {
      toast.success("Bank change request submitted for independent approval");
      setAcct("");
      setIfsc("");
      setBeneficiary("");
      queryClient.invalidateQueries({ queryKey: ["vendor", id] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const reviewMutation = useMutation({
    mutationFn: (vars: { reqId: string; decision: "approve" | "reject" }) =>
      api.reviewBankChange(id, vars.reqId, { decision: vars.decision }),
    onSuccess: () => {
      toast.success("Bank change request updated");
      queryClient.invalidateQueries({ queryKey: ["vendor", id] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const toggleArchiveMutation = useMutation({
    mutationFn: (active: boolean) => (active ? api.archiveVendor(id) : api.activateVendor(id)),
    onSuccess: () => {
      toast.success("Vendor status updated");
      queryClient.invalidateQueries({ queryKey: ["vendor", id] });
      queryClient.invalidateQueries({ queryKey: ["vendors"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  if (isLoading || !data) {
    return <div className="h-48 animate-pulse rounded-lg bg-[#F1F5F9]" />;
  }

  const v = data.vendor;
  const isApprover = ["CONTROLLER", "FINANCE_ADMIN"].includes(auth?.active_organization.role ?? "");

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <Link to="/vendors" className="text-xs font-medium text-[#0F766E] hover:underline">
            ← Back to Vendors
          </Link>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[#0F172A]">
            {String(v.name)}
          </h1>
          <p className="text-xs text-[#64748B]">
            Code: {String(v.vendor_code || v.id)} · GSTIN: {String(v.gstin || "—")} · Terms:{" "}
            {String(v.written_terms)}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge
            value={v.active ? "resolved" : "escalated"}
            label={v.active ? "Active" : "Archived"}
          />
          <button
            type="button"
            onClick={() => toggleArchiveMutation.mutate(Boolean(v.active))}
            className="h-9 rounded-md border border-[#E2E8F0] bg-white px-3 text-xs font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
          >
            {v.active ? "Archive vendor" : "Activate vendor"}
          </button>
        </div>
      </div>

      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px] space-y-2">
          <h2 className="text-sm font-semibold text-[#0F172A]">Tax &amp; Payment Profile</h2>
          <div className="grid grid-cols-2 gap-2 text-xs">
            <div>
              <span className="text-[#64748B]">PAN (masked):</span>{" "}
              <span className="font-mono text-[#0F172A]">{String(v.pan_masked || "—")}</span>
            </div>
            <div>
              <span className="text-[#64748B]">MSME:</span>{" "}
              <span className="uppercase text-[#0F172A]">{String(v.msme_category)}</span>
            </div>
            <div>
              <span className="text-[#64748B]">Active Bank Acct:</span>{" "}
              <span className="font-mono text-[#0F172A]">
                {String(v.bank_account_masked || "—")}
              </span>
            </div>
            <div>
              <span className="text-[#64748B]">IFSC:</span>{" "}
              <span className="font-mono text-[#0F172A]">{String(v.bank_ifsc || "—")}</span>
            </div>
          </div>
        </section>

        <section className="rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px] space-y-3">
          <h2 className="text-sm font-semibold text-[#0F172A]">Request Bank-Account Change</h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              bankReqMutation.mutate();
            }}
            className="grid grid-cols-1 gap-2 sm:grid-cols-3"
          >
            <input
              type="text"
              required
              value={acct}
              onChange={(e) => setAcct(e.target.value)}
              placeholder="New account no."
              className="h-9 rounded-md border border-[#E2E8F0] px-2.5 text-xs"
            />
            <input
              type="text"
              required
              value={ifsc}
              onChange={(e) => setIfsc(e.target.value)}
              placeholder="IFSC"
              className="h-9 rounded-md border border-[#E2E8F0] px-2.5 text-xs"
            />
            <input
              type="text"
              required
              value={beneficiary}
              onChange={(e) => setBeneficiary(e.target.value)}
              placeholder="Beneficiary name"
              className="h-9 rounded-md border border-[#E2E8F0] px-2.5 text-xs"
            />
            <button
              type="submit"
              disabled={bankReqMutation.isPending}
              className="h-9 rounded-md bg-[#0F766E] px-3 text-xs font-medium text-white hover:bg-[#115E59] sm:col-span-3"
            >
              Submit staged bank change (maker-checker protected)
            </button>
          </form>
        </section>
      </div>

      {data.bank_change_requests.length > 0 && (
        <section className="rounded-lg border border-[#E2E8F0] bg-white p-4">
          <h2 className="text-sm font-semibold text-[#0F172A]">Bank Change Approvals</h2>
          <div className="mt-2 divide-y divide-[#E2E8F0] text-xs">
            {data.bank_change_requests.map((r) => (
              <div key={String(r.id)} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                <div>
                  <span className="font-mono font-medium text-[#0F172A]">
                    {String(r.new_bank_account_masked)}
                  </span>{" "}
                  ({String(r.new_bank_ifsc)}) · {String(r.new_beneficiary_name)}
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge
                    value={r.status === "approved" ? "resolved" : "awaiting_information"}
                    label={String(r.status)}
                  />
                  {isApprover &&
                    r.status === "pending_approval" &&
                    r.requested_by_user_id !== auth?.user.id && (
                      <>
                        <button
                          type="button"
                          onClick={() =>
                            reviewMutation.mutate({ reqId: String(r.id), decision: "approve" })
                          }
                          className="rounded bg-[#0F766E] px-2.5 py-1 text-white"
                        >
                          Approve
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            reviewMutation.mutate({ reqId: String(r.id), decision: "reject" })
                          }
                          className="rounded border border-[#FECACA] px-2.5 py-1 text-[#B91C1C]"
                        >
                          Reject
                        </button>
                      </>
                    )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
      </div>
    </div>
  );
}
