import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { api } from "@/services/api";
import { useAuth } from "@/app/AuthContext";
import { StatusBadge } from "@/components/shared/StatusBadge";

export function SecuritySettingsPage() {
  const { auth, clearAuth } = useAuth();
  const queryClient = useQueryClient();

  const [mfaSetup, setMfaSetup] = useState<{
    secret: string;
    provisioning_uri: string;
    recovery_codes: string[];
  } | null>(null);
  const [totpCode, setTotpCode] = useState("");
  const [error, setError] = useState<string | null>(null);

  const handleSetupMfa = async () => {
    setError(null);
    try {
      const res = await api.setupMfa();
      setMfaSetup(res);
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const handleEnableMfa = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.enableMfa(totpCode.trim());
      setMfaSetup(null);
      setTotpCode("");
      await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
      toast.success("TOTP MFA enabled and verified for this session.");
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const handleLogoutAll = async () => {
    await api.logoutAll();
    clearAuth();
  };

  return (
    <div className="flex flex-col gap-5 lg:h-full lg:min-h-0">
      <div className="shrink-0">
        <h1 className="text-2xl font-semibold tracking-tight text-[#0F172A]">Security & MFA</h1>
        <p className="text-sm text-[#475569]">
          Manage TOTP multi-factor authentication, recovery codes, and active sessions
        </p>
      </div>

      <div className="space-y-5 lg:min-h-0 lg:flex-1 lg:overflow-y-auto lg:pr-1">

      <section className="rounded-lg border border-[#E2E8F0] bg-white p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-[#0F172A]">Two-factor authentication (TOTP)</h2>
            <p className="text-xs text-[#64748B]">
              Mandatory for privileged financial roles (CONTROLLER, FINANCE_ADMIN).
            </p>
          </div>
          <StatusBadge
            value={auth?.user.mfa_enabled ? "resolved" : "awaiting_information"}
            label={auth?.user.mfa_enabled ? "Enabled" : "Not enabled"}
          />
        </div>

        {!mfaSetup ? (
          <button
            type="button"
            onClick={handleSetupMfa}
            className="h-9 rounded-md bg-[#0F766E] px-4 text-[13px] font-medium text-white hover:bg-[#115E59]"
          >
            {auth?.user.mfa_enabled ? "Rotate TOTP secret" : "Set up TOTP MFA"}
          </button>
        ) : (
          <div className="space-y-3 rounded-md border border-[#E2E8F0] bg-[#F8FAFC] p-4 text-xs">
            <div>
              <span className="font-semibold text-[#0F172A]">Secret key:</span>{" "}
              <code className="rounded bg-white px-1.5 py-0.5">{mfaSetup.secret}</code>
            </div>
            <div>
              <div className="font-semibold text-[#0F172A]">
                Save these single-use recovery codes securely:
              </div>
              <div className="mt-1.5 grid grid-cols-2 gap-1.5 sm:grid-cols-4">
                {mfaSetup.recovery_codes.map((c) => (
                  <code key={c} className="rounded border border-[#E2E8F0] bg-white px-2 py-1 text-center">
                    {c}
                  </code>
                ))}
              </div>
            </div>
            <form onSubmit={handleEnableMfa} className="flex items-end gap-2 pt-2">
              <div>
                <label className="block font-medium text-[#475569]">Enter 6-digit code</label>
                <input
                  type="text"
                  required
                  value={totpCode}
                  onChange={(e) => setTotpCode(e.target.value)}
                  className="mt-1 h-9 rounded-md border border-[#E2E8F0] bg-white px-3 tabular-nums"
                />
              </div>
              <button
                type="submit"
                className="h-9 rounded-md bg-[#0F766E] px-4 font-medium text-white hover:bg-[#115E59]"
              >
                Confirm & enable
              </button>
            </form>
          </div>
        )}

        {error && <p className="text-xs text-[#B91C1C]">{error}</p>}
      </section>

      <section className="rounded-lg border border-[#E2E8F0] bg-white p-5">
        <h2 className="text-sm font-semibold text-[#0F172A]">Session management</h2>
        <p className="mt-1 text-xs text-[#64748B]">
          Revoke all active refresh-token families across all devices and browsers.
        </p>
        <button
          type="button"
          onClick={handleLogoutAll}
          className="mt-3 h-9 rounded-md border border-[#FECACA] bg-white px-4 text-[13px] font-medium text-[#B91C1C] hover:bg-[#FEF2F2]"
        >
          Sign out of all sessions
        </button>
      </section>
      </div>
    </div>
  );
}
