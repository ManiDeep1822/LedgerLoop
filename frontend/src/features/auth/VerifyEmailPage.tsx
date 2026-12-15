import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/services/api";

export function VerifyEmailPage() {
  const [searchParams] = useSearchParams();
  const [token, setToken] = useState(searchParams.get("token") ?? "");
  const [submitting, setSubmitting] = useState(false);
  const [verified, setVerified] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await api.verifyEmail(token.trim());
      setVerified(true);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] p-4">
      <div className="w-full max-w-sm rounded-lg border border-[#E2E8F0] bg-white p-6">
        <h1 className="text-base font-semibold text-[#0F172A]">Verify email address</h1>
        <p className="mt-1 text-xs text-[#64748B]">
          Confirm your work email address using your verification token.
        </p>

        {verified ? (
          <div className="mt-4 space-y-3 text-xs">
            <div className="rounded border border-[#BBF7D0] bg-[#F0FDF4] px-3 py-2 text-[#166534]">
              Email address verified successfully.
            </div>
            <Link
              to="/exceptions"
              className="inline-flex h-9 w-full items-center justify-center rounded-md bg-[#0F766E] text-[13px] font-medium text-white hover:bg-[#115E59]"
            >
              Continue to workspace
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="mt-4 space-y-3 text-[13px]">
            <div>
              <label htmlFor="verify-token" className="block font-medium text-[#475569]">
                Verification token
              </label>
              <input
                id="verify-token"
                type="text"
                required
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder="Paste verification token"
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3"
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
              {submitting ? "Verifying..." : "Verify email"}
            </button>
          </form>
        )}

        <div className="mt-4 border-t border-[#E2E8F0] pt-3 text-center text-xs text-[#64748B]">
          <Link to="/login" className="font-medium text-[#0F766E] hover:underline">
            Return to sign in
          </Link>
        </div>
      </div>
    </div>
  );
}
