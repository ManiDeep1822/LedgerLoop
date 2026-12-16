import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";

export function ChartOfAccountsPage() {
  const qc = useQueryClient();
  const [typeFilter, setTypeFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [accountType, setAccountType] = useState("expense");
  const [parentId, setParentId] = useState("");
  const [isPostable, setIsPostable] = useState(true);
  const [isControl, setIsControl] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ["accounting", "accounts", typeFilter, statusFilter],
    queryFn: ({ signal }) =>
      api.listAccounts(
        {
          account_type: typeFilter || undefined,
          status: statusFilter || undefined,
        },
        signal
      ),
  });

  const bootstrapMut = useMutation({
    mutationFn: () => api.bootstrapCoaTemplate("india_standard"),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["accounting", "accounts"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const createMut = useMutation({
    mutationFn: () =>
      api.createAccount({
        code,
        name,
        account_type: accountType,
        parent_account_id: parentId || null,
        is_postable: isPostable,
        is_control_account: isControl,
      }),
    onSuccess: () => {
      setErrorMsg(null);
      setShowCreate(false);
      setCode("");
      setName("");
      setParentId("");
      qc.invalidateQueries({ queryKey: ["accounting", "accounts"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const toggleStatusMut = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      api.updateAccount(id, { status }),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["accounting", "accounts"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const deleteMut = useMutation({
    mutationFn: (id: string) => api.deleteAccount(id),
    onSuccess: () => {
      setErrorMsg(null);
      qc.invalidateQueries({ queryKey: ["accounting", "accounts"] });
    },
    onError: (e: Error) => setErrorMsg(e.message),
  });

  const accounts = data?.items ?? [];

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-semibold tracking-tight text-[#0F172A]">
            Chart of Accounts
          </h1>
          <p className="mt-0.5 text-[13px] text-[#64748B]">
            Tenant-isolated GL account hierarchy with postable, control, and archival controls.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => bootstrapMut.mutate()}
            disabled={bootstrapMut.isPending}
            className="rounded-md border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] font-medium text-[#0F172A] hover:bg-[#F8FAFC]"
          >
            Seed Starter COA
          </button>
          <button
            type="button"
            onClick={() => setShowCreate(true)}
            className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white hover:bg-[#0D9488]"
          >
            New Account
          </button>
        </div>
      </div>
      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      {errorMsg && (
        <div className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-[13px] text-red-700">
          {errorMsg}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-3 rounded-lg border border-[#E2E8F0] bg-white px-4 py-3">
        <select
          aria-label="Filter by account type"
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[13px] text-[#0F172A]"
        >
          <option value="">All types</option>
          <option value="asset">Asset</option>
          <option value="liability">Liability</option>
          <option value="equity">Equity</option>
          <option value="income">Income</option>
          <option value="expense">Expense</option>
        </select>
        <select
          aria-label="Filter by status"
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-[13px] text-[#0F172A]"
        >
          <option value="">All statuses</option>
          <option value="active">Active</option>
          <option value="archived">Archived</option>
        </select>
      </div>

      <div className="rounded-lg border border-[#E2E8F0] bg-white overflow-x-auto">
        {isLoading ? (
          <div className="p-6 text-[13px] text-[#64748B]">Loading accounts...</div>
        ) : accounts.length === 0 ? (
          <div className="p-6 text-center text-[13px] text-[#64748B]">
            No accounts found. Seed the starter COA template or create an account.
          </div>
        ) : (
          <table className="w-full text-left text-[13px]">
            <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] text-[11px] font-semibold uppercase tracking-wider text-[#64748B]">
              <tr>
                <th className="px-4 py-2.5">Code</th>
                <th className="px-4 py-2.5">Account Name</th>
                <th className="px-4 py-2.5">Type</th>
                <th className="px-4 py-2.5">Normal</th>
                <th className="px-4 py-2.5">Flags</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]">
              {accounts.map((a) => {
                const isGroup = !a.is_postable;
                return (
                  <tr key={String(a.id)} className={isGroup ? "bg-[#F8FAFC]/60" : "hover:bg-[#F8FAFC]"}>
                    <td className="px-4 py-2.5 font-mono text-[12px] font-medium text-[#0F172A]">
                      {String(a.code)}
                    </td>
                    <td className={`px-4 py-2.5 text-[#0F172A] ${isGroup ? "font-semibold" : "pl-7"}`}>
                      {String(a.name)}
                    </td>
                    <td className="px-4 py-2.5 capitalize text-[#475569]">
                      {String(a.account_type)}
                    </td>
                    <td className="px-4 py-2.5 capitalize text-[#475569]">
                      {String(a.normal_balance)}
                    </td>
                    <td className="px-4 py-2.5 text-[11px] text-[#64748B]">
                      {a.is_postable ? "Postable" : "Group"}
                      {a.is_control_account ? " · Control" : ""}
                    </td>
                    <td className="px-4 py-2.5">
                      <span
                        className={`inline-flex rounded px-2 py-0.5 text-[11px] font-medium ${
                          a.status === "active"
                            ? "bg-emerald-50 text-emerald-700"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {String(a.status)}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-right space-x-2">
                      <button
                        type="button"
                        onClick={() =>
                          toggleStatusMut.mutate({
                            id: String(a.id),
                            status: a.status === "active" ? "archived" : "active",
                          })
                        }
                        className="text-[12px] font-medium text-[#475569] hover:text-[#0F172A]"
                      >
                        {a.status === "active" ? "Archive" : "Activate"}
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteMut.mutate(String(a.id))}
                        className="text-[12px] font-medium text-red-600 hover:text-red-700"
                      >
                        Delete
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {showCreate && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4">
          <div className="w-full max-w-md rounded-lg border border-[#E2E8F0] bg-white p-5 shadow-lg">
            <h2 className="text-[16px] font-semibold text-[#0F172A]">Create GL Account</h2>
            <div className="mt-4 space-y-3">
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Code</label>
                <input
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  placeholder="e.g. 5400"
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
                />
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Name</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Travel & Conveyance"
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
                />
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">Type</label>
                <select
                  value={accountType}
                  onChange={(e) => setAccountType(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
                >
                  <option value="asset">Asset</option>
                  <option value="liability">Liability</option>
                  <option value="equity">Equity</option>
                  <option value="income">Income</option>
                  <option value="expense">Expense</option>
                </select>
              </div>
              <div>
                <label className="block text-[12px] font-medium text-[#475569]">
                  Parent Account (optional)
                </label>
                <select
                  value={parentId}
                  onChange={(e) => setParentId(e.target.value)}
                  className="mt-1 w-full rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px]"
                >
                  <option value="">None</option>
                  {accounts
                    .filter((a) => a.account_type === accountType)
                    .map((a) => (
                      <option key={String(a.id)} value={String(a.id)}>
                        {String(a.code)} — {String(a.name)}
                      </option>
                    ))}
                </select>
              </div>
              <div className="flex items-center gap-4 pt-1">
                <label className="flex items-center gap-2 text-[13px] text-[#0F172A]">
                  <input
                    type="checkbox"
                    checked={isPostable}
                    onChange={(e) => setIsPostable(e.target.checked)}
                  />
                  Postable
                </label>
                <label className="flex items-center gap-2 text-[13px] text-[#0F172A]">
                  <input
                    type="checkbox"
                    checked={isControl}
                    onChange={(e) => setIsControl(e.target.checked)}
                  />
                  Control account
                </label>
              </div>
            </div>
            <div className="mt-5 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowCreate(false)}
                className="rounded-md border border-[#E2E8F0] px-3 py-1.5 text-[13px] font-medium text-[#475569]"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => createMut.mutate()}
                disabled={!code.trim() || !name.trim() || createMut.isPending}
                className="rounded-md bg-[#0F766E] px-3 py-1.5 text-[13px] font-medium text-white disabled:opacity-50"
              >
                Create Account
              </button>
            </div>
          </div>
        </div>
      )}
      </div>
    </div>
  );
}
