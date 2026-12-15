import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { api, type AuthMeResponse } from "@/services/api";

export function useAuth() {
  const queryClient = useQueryClient();
  const { data, isPending, isError, refetch } = useQuery<AuthMeResponse>({
    queryKey: ["auth-me"],
    queryFn: ({ signal }) => api.getMe(signal),
    retry: false,
  });

  const clearAuth = () => {
    queryClient.removeQueries({ queryKey: ["auth-me"] });
    queryClient.clear();
  };

  return {
    auth: isError ? null : (data ?? null),
    isLoading: isPending,
    refetchAuth: refetch,
    clearAuth,
  };
}

export function RequireAuth() {
  const { auth, isLoading } = useAuth();
  const location = useLocation();

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#F8FAFC] text-sm text-[#64748B]">
        Verifying workspace session...
      </div>
    );
  }

  if (!auth) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  return <Outlet />;
}
