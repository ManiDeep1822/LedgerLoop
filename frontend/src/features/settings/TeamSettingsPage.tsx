import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/services/api";
import { useAuth } from "@/app/AuthContext";
import { formatINR } from "@/lib/format";
import { StatusBadge } from "@/components/shared/StatusBadge";

const ROLES = ["AP_ANALYST", "AP_LEAD", "CONTROLLER", "FINANCE_ADMIN", "AUDITOR"];

export function TeamSettingsPage() {
  const { auth } = useAuth();
  const queryClient = useQueryClient();

  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState("AP_ANALYST");
  const [inviteLimitInr, setInviteLimitInr] = useState("50000");

  const { data, isLoading } = useQuery({
    queryKey: ["org-members"],
    queryFn: ({ signal }) => api.listMembers(signal),
  });

  const inviteMutation = useMutation({
    mutationFn: () =>
      api.createInvitation({
        email: inviteEmail.trim(),
        role: inviteRole,
        approval_limit_paise: Math.round(Number.parseFloat(inviteLimitInr || "0") * 100),
      }),
    onSuccess: (res) => {
      setInviteEmail("");
      queryClient.invalidateQueries({ queryKey: ["org-members"] });
      toast.success(`Invitation created for ${res.email}`);
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const updateMutation = useMutation({
    mutationFn: (vars: { id: string; role?: string; status?: string }) =>
      api.updateMembership(vars.id, { role: vars.role, status: vars.status }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["org-members"] });
      toast.success("Membership updated; active sessions for user refreshed/revoked.");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const isAdmin = auth?.active_organization.role === "FINANCE_ADMIN";

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Team & Roles</h1>
        <p className="text-sm text-[#475569]">
          Manage organization memberships, approval limits, and invitations
        </p>
      </div>

      {isAdmin && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            inviteMutation.mutate();
          }}
          className="flex shrink-0 flex-wrap items-end gap-3 rounded-lg border border-[#E2E8F0] bg-white p-4 text-[13px]"
        >
          <div className="min-w-[200px] flex-1">
            <label className="block text-xs font-medium text-[#475569]">Invite email</label>
            <input
              type="email"
              required
              value={inviteEmail}
              onChange={(e) => setInviteEmail(e.target.value)}
              placeholder="analyst@company.com"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-2.5"
            />
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Role</label>
            <select
              value={inviteRole}
              onChange={(e) => setInviteRole(e.target.value)}
              className="mt-1 h-9 rounded-md border border-[#E2E8F0] bg-white px-2.5"
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-[#475569]">Limit (INR)</label>
            <input
              type="number"
              value={inviteLimitInr}
              onChange={(e) => setInviteLimitInr(e.target.value)}
              className="mt-1 h-9 w-32 rounded-md border border-[#E2E8F0] px-2.5 tabular-nums"
            />
          </div>
          <button
            type="submit"
            disabled={inviteMutation.isPending}
            className="h-9 rounded-md bg-[#0F766E] px-4 font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
          >
            {inviteMutation.isPending ? "Sending..." : "Invite member"}
          </button>
        </form>
      )}

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
        {isLoading ? (
          <div className="h-40 animate-pulse bg-[#F1F5F9]" />
        ) : (
          <div className="min-h-0 flex-1 overflow-auto">
            <table className="w-full border-collapse text-left text-[13px]">
              <thead className="sticky top-0 z-10 bg-[#F8FAFC] shadow-[inset_0_-1px_0_#E2E8F0]">
                <tr className="text-xs font-medium text-[#64748B]">
                  <th className="px-4 py-2.5">Member</th>
                  <th className="px-4 py-2.5">Role</th>
                  <th className="px-4 py-2.5 text-right">Approval limit</th>
                  <th className="px-4 py-2.5">Status</th>
                  {isAdmin && <th className="px-4 py-2.5 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E2E8F0]">
                {(data?.members ?? []).map((m) => (
                  <tr key={m.id} className="h-12">
                    <td className="px-4 py-2">
                      <div className="font-medium text-[#0F172A]">{m.full_name}</div>
                      <div className="text-xs text-[#64748B]">{m.email}</div>
                    </td>
                    <td className="px-4 py-2 text-[#475569]">
                      {isAdmin && m.user_id !== auth?.user.id && m.status === "active" ? (
                        <select
                          aria-label={`Role for ${m.email}`}
                          value={m.role}
                          onChange={(e) => updateMutation.mutate({ id: m.id, role: e.target.value })}
                          className="h-8 rounded border border-[#E2E8F0] bg-white px-2 text-xs text-[#0F172A]"
                        >
                          {ROLES.map((r) => (
                            <option key={r} value={r}>
                              {r}
                            </option>
                          ))}
                        </select>
                      ) : (
                        m.role
                      )}
                    </td>
                    <td className="px-4 py-2 text-right tabular-nums text-[#0F172A]">
                      {formatINR(m.approval_limit_paise)}
                    </td>
                    <td className="px-4 py-2">
                      <StatusBadge
                        value={m.status === "active" ? "resolved" : "escalated"}
                        label={m.status}
                      />
                    </td>
                    {isAdmin && (
                      <td className="px-4 py-2 text-right">
                        {m.user_id !== auth?.user.id && m.status === "active" && (
                          <button
                            type="button"
                            onClick={() => updateMutation.mutate({ id: m.id, status: "revoked" })}
                            className="rounded border border-[#FECACA] bg-white px-2.5 py-1 text-xs font-medium text-[#B91C1C] hover:bg-[#FEF2F2]"
                          >
                            Revoke
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
      {(data?.pending_invitations?.length ?? 0) > 0 && (
        <div className="shrink-0 rounded-lg border border-[#E2E8F0] bg-white p-4">
          <h2 className="text-xs font-semibold uppercase tracking-wide text-[#64748B]">
            Pending invitations ({data?.pending_invitations.length})
          </h2>
          <div className="mt-2 divide-y divide-[#E2E8F0] text-[13px]">
            {data?.pending_invitations.map((inv) => (
              <div key={inv.id} className="flex items-center justify-between py-2">
                <span className="font-medium text-[#0F172A]">{inv.email}</span>
                <span className="text-xs text-[#475569]">{inv.role}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
