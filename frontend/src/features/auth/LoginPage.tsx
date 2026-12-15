import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";

export function LoginPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [mfaCode, setMfaCode] = useState("");
  const [needsMfa, setNeedsMfa] = useState(false);
  const [useRecovery, setUseRecovery] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await api.login({ email: email.trim(), password });
      if (res.user.mfa_required_for_action) {
        setNeedsMfa(true);
        setSubmitting(false);
        return;
      }
      await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
      navigate("/exceptions", { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  const handleMfaVerify = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (useRecovery) {
        await api.recoverMfa(mfaCode.trim());
      } else {
        await api.verifyMfa(mfaCode.trim());
      }
      await queryClient.invalidateQueries({ queryKey: ["auth-me"] });
      navigate("/exceptions", { replace: true });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] p-4">
      <div className="w-full max-w-sm rounded-lg border border-[#E2E8F0] bg-white p-6">
        <div className="flex items-center gap-2.5 border-b border-[#E2E8F0] pb-4">
          <svg
            width="22"
            height="22"
            viewBox="0 0 24 24"
            fill="none"
            aria-hidden="true"
            className="text-[#0F766E]"
          >
            <rect x="3" y="4" width="12" height="16" rx="2" stroke="currentColor" strokeWidth="2" />
            <path d="M15 9h4a2 2 0 0 1 2 2v5a4 4 0 0 1-4 4H9" stroke="currentColor" strokeWidth="2" />
          </svg>
          <div>
            <h1 className="text-base font-semibold text-[#0F172A]">Sign in to LedgerLoop</h1>
            <p className="text-xs text-[#64748B]">Enterprise Accounts Payable ERP</p>
          </div>
        </div>

        {!needsMfa ? (
          <form onSubmit={handleLogin} className="mt-4 space-y-3.5 text-[13px]">
            <div>
              <label htmlFor="login-email" className="block font-medium text-[#475569]">
                Work email
              </label>
              <input
                id="login-email"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="name@company.com"
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3 text-[#0F172A] focus:border-[#0F766E] focus:outline-none"
              />
            </div>

            <div>
              <div className="flex items-center justify-between">
                <label htmlFor="login-password" className="block font-medium text-[#475569]">
                  Password
                </label>
                <Link to="/reset-password" className="text-xs text-[#0F766E] hover:underline">
                  Forgot password?
                </Link>
              </div>
              <input
                id="login-password"
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3 text-[#0F172A] focus:border-[#0F766E] focus:outline-none"
              />
            </div>

            {error && (
              <div className="rounded border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs text-[#B91C1C]">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="h-9 w-full rounded-md bg-[#0F766E] font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
            >
              {submitting ? "Signing in..." : "Sign in"}
            </button>
          </form>
        ) : (
          <form onSubmit={handleMfaVerify} className="mt-4 space-y-3.5 text-[13px]">
            <div>
              <div className="flex items-center justify-between">
                <label htmlFor="mfa-code" className="block font-medium text-[#475569]">
                  {useRecovery ? "Single-use recovery code" : "Authenticator TOTP code"}
                </label>
                <button
                  type="button"
                  onClick={() => {
                    setUseRecovery((prev) => !prev);
                    setMfaCode("");
                    setError(null);
                  }}
                  className="text-xs text-[#0F766E] hover:underline"
                >
                  {useRecovery ? "Use authenticator code" : "Use recovery code"}
                </button>
              </div>
              <input
                id="mfa-code"
                type="text"
                required
                value={mfaCode}
                onChange={(e) => setMfaCode(e.target.value)}
                placeholder={useRecovery ? "Recovery code" : "6-digit code"}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3 text-[#0F172A] tabular-nums focus:border-[#0F766E] focus:outline-none"
              />
            </div>

            {error && (
              <div className="rounded border border-[#FECACA] bg-[#FEF2F2] px-3 py-2 text-xs text-[#B91C1C]">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="h-9 w-full rounded-md bg-[#0F766E] font-medium text-white hover:bg-[#115E59] disabled:opacity-50"
            >
              {submitting ? "Verifying..." : "Verify MFA"}
            </button>
          </form>
        )}

        <div className="mt-4 flex items-center justify-between border-t border-[#E2E8F0] pt-3 text-xs text-[#64748B]">
          <Link to="/onboarding" className="font-medium text-[#0F766E] hover:underline">
            Create workspace
          </Link>
          <Link to="/accept-invite" className="font-medium text-[#0F766E] hover:underline">
            Accept invitation
          </Link>
        </div>
      </div>
    </div>
  );
}
