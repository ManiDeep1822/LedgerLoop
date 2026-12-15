import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "@/services/api";

export function AcceptInvitePage() {
  const [searchParams] = useSearchParams();
  const [token, setToken] = useState(searchParams.get("token") ?? "");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [accepted, setAccepted] = useState<{ org_id: string; role: string } | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const res = await api.acceptInvitation({
        token: token.trim(),
        full_name: fullName.trim(),
        password,
      });
      setAccepted({ org_id: res.org_id, role: res.role });
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] p-4">
      <div className="w-full max-w-sm rounded-lg border border-[#E2E8F0] bg-white p-6">
        <h1 className="text-base font-semibold text-[#0F172A]">Accept workspace invitation</h1>
        <p className="mt-1 text-xs text-[#64748B]">
          Join an existing LedgerLoop organization with your invitation token.
        </p>

        {accepted ? (
          <div className="mt-4 space-y-3 text-xs">
            <div className="rounded border border-[#BBF7D0] bg-[#F0FDF4] px-3 py-2 text-[#166534]">
              Invitation accepted. Role assigned: <span className="font-semibold">{accepted.role}</span>.
            </div>
            <Link
              to="/login"
              className="inline-flex h-9 w-full items-center justify-center rounded-md bg-[#0F766E] text-[13px] font-medium text-white hover:bg-[#115E59]"
            >
              Sign in to workspace
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="mt-4 space-y-3 text-[13px]">
            <div>
              <label htmlFor="invite-token" className="block font-medium text-[#475569]">
                Invitation token
              </label>
              <input
                id="invite-token"
                type="text"
                required
                value={token}
                onChange={(e) => setToken(e.target.value)}
                placeholder="Paste invitation token"
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3"
              />
            </div>

            <div>
              <label htmlFor="invite-name" className="block font-medium text-[#475569]">
                Full name
              </label>
              <input
                id="invite-name"
                type="text"
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Aarav Mehta"
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3"
              />
            </div>

            <div>
              <label htmlFor="invite-password" className="block font-medium text-[#475569]">
                Password (min 8 chars)
              </label>
              <input
                id="invite-password"
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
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
              {submitting ? "Accepting..." : "Accept invitation"}
            </button>
          </form>
        )}

        <div className="mt-4 border-t border-[#E2E8F0] pt-3 text-center text-xs text-[#64748B]">
          Already a member?{" "}
          <Link to="/login" className="font-medium text-[#0F766E] hover:underline">
            Sign in
          </Link>
        </div>
      </div>
    </div>
  );
}
