import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/services/api";

export function ResetPasswordPage() {
  const [email, setEmail] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [step, setStep] = useState<"request" | "confirm" | "done">("request");
  const [error, setError] = useState<string | null>(null);

  const handleRequest = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.requestPasswordReset(email.trim());
      setStep("confirm");
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const handleConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.confirmPasswordReset({ token: token.trim(), new_password: newPassword });
      setStep("done");
    } catch (err) {
      setError((err as Error).message);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] p-4">
      <div className="w-full max-w-sm rounded-lg border border-[#E2E8F0] bg-white p-6">
        <h1 className="text-base font-semibold text-[#0F172A]">Reset password</h1>

        {step === "request" && (
          <form onSubmit={handleRequest} className="mt-4 space-y-3 text-[13px]">
            <div>
              <label className="block font-medium text-[#475569]">Work email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3"
              />
            </div>
            {error && <p className="text-xs text-[#B91C1C]">{error}</p>}
            <button
              type="submit"
              className="h-9 w-full rounded-md bg-[#0F766E] font-medium text-white hover:bg-[#115E59]"
            >
              Send reset token
            </button>
          </form>
        )}

        {step === "confirm" && (
          <form onSubmit={handleConfirm} className="mt-4 space-y-3 text-[13px]">
            <div>
              <label className="block font-medium text-[#475569]">Reset token</label>
              <input
                type="text"
                required
                value={token}
                onChange={(e) => setToken(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3"
              />
            </div>
            <div>
              <label className="block font-medium text-[#475569]">New password</label>
              <input
                type="password"
                required
                minLength={8}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3"
              />
            </div>
            {error && <p className="text-xs text-[#B91C1C]">{error}</p>}
            <button
              type="submit"
              className="h-9 w-full rounded-md bg-[#0F766E] font-medium text-white hover:bg-[#115E59]"
            >
              Reset password
            </button>
          </form>
        )}

        {step === "done" && (
          <div className="mt-4 space-y-3 text-xs text-[#166534]">
            <p>Password reset complete. All prior sessions have been revoked.</p>
            <Link to="/login" className="inline-block font-medium text-[#0F766E] underline">
              Return to sign in
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}
