import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/services/api";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function VendorsPage() {
  const queryClient = useQueryClient();
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState("active");
  const [showForm, setShowForm] = useState(false);

  const [name, setName] = useState("");
  const [vendorCode, setVendorCode] = useState("");
  const [gstin, setGstin] = useState("");
  const [pan, setPan] = useState("");
  const [msmeCategory, setMsmeCategory] = useState("none");
  const [bankAccount, setBankAccount] = useState("");
  const [bankIfsc, setBankIfsc] = useState("");
  const [writtenTerms, setWrittenTerms] = useState("Net 30");

  const { data, isLoading } = useQuery({
    queryKey: ["vendors", q, statusFilter],
    queryFn: ({ signal }) => api.listVendors({ q, status: statusFilter }, signal),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      api.createVendor({
        name: name.trim(),
        vendor_code: vendorCode.trim() || undefined,
        gstin: gstin.trim(),
        pan: pan.trim(),
        msme_category: msmeCategory,
        bank_account_number: bankAccount.trim(),
        bank_ifsc: bankIfsc.trim(),
        written_terms: writtenTerms.trim(),
      }),
    onSuccess: () => {
      toast.success("Vendor created");
      setShowForm(false);
      setName("");
      setVendorCode("");
      setGstin("");
      setPan("");
      setBankAccount("");
      setBankIfsc("");
      queryClient.invalidateQueries({ queryKey: ["vendors"] });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const items = data?.items ?? [];

  return (
    <div className="flex flex-col gap-4 lg:h-full lg:min-h-0">
      <div className="flex shrink-0 flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Vendors</h1>
          <p className="text-sm text-[#475569]">
            Tenant-isolated supplier master directory with masked PAN &amp; bank credentials
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowForm((v) => !v)}
          className="h-9 rounded-md bg-[#0F766E] px-3.5 text-[13px] font-medium text-white hover:bg-[#115E59]"
        >
          {showForm ? "Close form" : "Add vendor"}
        </button>
      </div>

      {showForm && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createMutation.mutate();
          }}
          className="grid shrink-0 grid-cols-1 gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px] md:grid-cols-4"
        >
          <div>
            <label className="block text-xs font-medium text-[#475569]">Legal / Business Name</label>
            <input
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Apex Freight Pvt Ltd"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Vendor Code</label>
            <input
              type="text"
              value={vendorCode}
              onChange={(e) => setVendorCode(e.target.value)}
              placeholder="APEX-01"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">GSTIN</label>
            <input
              type="text"
              value={gstin}
              onChange={(e) => setGstin(e.target.value)}
              placeholder="29ABCDE1234F1Z5"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">PAN (encrypted at rest)</label>
            <input
              type="text"
              value={pan}
              onChange={(e) => setPan(e.target.value)}
              placeholder="ABCDE1234F"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">MSME Category</label>
            <select
              value={msmeCategory}
              onChange={(e) => setMsmeCategory(e.target.value)}
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] bg-white px-2.5"
            >
              <option value="none">None</option>
              <option value="micro">Micro</option>
              <option value="small">Small</option>
              <option value="medium">Medium</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Bank Account</label>
            <input
              type="text"
              value={bankAccount}
              onChange={(e) => setBankAccount(e.target.value)}
              placeholder="009911223344"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">IFSC</label>
            <input
              type="text"
              value={bankIfsc}
              onChange={(e) => setBankIfsc(e.target.value)}
              placeholder="HDFC0001234"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div className="flex items-end gap-2">
            <div className="flex-1">
              <label className="block text-xs font-medium text-[#475569]">Payment Terms</label>
              <input
                type="text"
                value={writtenTerms}
                onChange={(e) => setWrittenTerms(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
              />
            </div>
            <button
              type="submit"
              disabled={createMutation.isPending}
              className="h-9 rounded-md bg-[#0F766E] px-4 font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
            >
              Save
            </button>
          </div>
        </form>
      )}

      <div className="flex shrink-0 flex-wrap items-center gap-2">
        <input
          type="search"
          aria-label="Search vendors"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search vendor name, code, or GSTIN..."
          className="h-9 w-72 rounded-md border border-[#E2E8F0] bg-white px-3 text-[13px]"
        />
        <select
          aria-label="Vendor status filter"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="h-9 rounded-md border border-[#E2E8F0] bg-white px-2.5 text-[13px]"
        >
          <option value="active">Active</option>
          <option value="archived">Archived</option>
          <option value="all">All</option>
        </select>
      </div>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        {isLoading ? (
          <div className="h-40 animate-pulse bg-[#F1F5F9]" />
        ) : items.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#64748B]">No vendors match the current filter.</div>
        ) : (
          <div className="min-h-0 flex-1 overflow-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead className="sticky top-0 z-10 bg-[#F8FAFC] shadow-[inset_0_-1px_0_#E2E8F0]">
                <tr className="text-xs font-medium text-[#64748B]">
                  <th className="px-4 py-2.5">Code</th>
                  <th className="px-4 py-2.5">Vendor Name</th>
                  <th className="px-4 py-2.5">GSTIN</th>
                  <th className="px-4 py-2.5">PAN</th>
                  <th className="px-4 py-2.5">Bank Account</th>
                  <th className="px-4 py-2.5">MSME</th>
                  <th className="px-4 py-2.5">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {items.map((v) => (
                  <tr key={String(v.id)} className="h-12 hover:bg-[#F8FAFC]">
                    <td className="px-4 py-2 font-mono text-xs text-[#475569]">
                      <Link to={`/vendors/${v.id}`} className="font-medium text-[#0F766E] hover:underline">
                        {String(v.vendor_code || v.id)}
                      </Link>
                    </td>
                    <td className="px-4 py-2 font-medium text-[#0F172A]">
                      <Link to={`/vendors/${v.id}`} className="hover:underline">
                        {String(v.name)}
                      </Link>
                    </td>
                    <td className="px-4 py-2 font-mono text-xs text-[#475569]">{String(v.gstin || "—")}</td>
                    <td className="px-4 py-2 font-mono text-xs text-[#475569]">{String(v.pan_masked || "—")}</td>
                    <td className="px-4 py-2 font-mono text-xs text-[#475569]">
                      {String(v.bank_account_masked || "—")}
                    </td>
                    <td className="px-4 py-2 text-xs uppercase text-[#475569]">{String(v.msme_category)}</td>
                    <td className="px-4 py-2">
                      <StatusBadge
                        value={v.active ? "resolved" : "escalated"}
                        label={v.active ? "Active" : "Archived"}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
