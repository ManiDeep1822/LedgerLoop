import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { api } from "@/services/api";

export function OnboardingPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [orgName, setOrgName] = useState("");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await api.registerOrg({
        organization_name: orgName.trim(),
        full_name: fullName.trim(),
        email: email.trim(),
        password,
      });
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
      <div className="w-full max-w-md rounded-lg border border-[#E2E8F0] bg-white p-6">
        <h1 className="text-lg font-semibold text-[#0F172A]">Create organization workspace</h1>
        <p className="mt-1 text-xs text-[#64748B]">
          Provisions a tenant-isolated PostgreSQL workspace and Hindsight memory bank.
        </p>

        <form onSubmit={handleSubmit} className="mt-4 space-y-3 text-[13px]">
          <div>
            <label htmlFor="org-name" className="block font-medium text-[#475569]">
              Organization name
            </label>
            <input
              id="org-name"
              type="text"
              required
              value={orgName}
              onChange={(e) => setOrgName(e.target.value)}
              placeholder="Acme Logistics Pvt Ltd"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3"
            />
          </div>

          <div>
            <label htmlFor="admin-name" className="block font-medium text-[#475569]">
              Your full name
            </label>
            <input
              id="admin-name"
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Priya Nair"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3"
            />
          </div>

          <div>
            <label htmlFor="admin-email" className="block font-medium text-[#475569]">
              Work email
            </label>
            <input
              id="admin-email"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="priya@acmelogistics.in"
              className="mt-1 h-9 w-full rounded-md border border-[#E2E8F0] px-3"
            />
          </div>

          <div>
            <label htmlFor="admin-password" className="block font-medium text-[#475569]">
              Password (min 8 chars)
            </label>
            <input
              id="admin-password"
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
            {submitting ? "Creating workspace..." : "Create workspace"}
          </button>
        </form>

        <div className="mt-4 border-t border-[#E2E8F0] pt-3 text-center text-xs text-[#64748B]">
          Already have an account?{" "}
          <Link to="/login" className="font-medium text-[#0F766E] hover:underline">
            Sign in
          </Link>
        </div>
      </div>
    </div>
  );
}
