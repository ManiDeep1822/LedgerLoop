import type {
  ApiErrorEnvelope,
  AuditEvent,
  EvaluationResultRow,
  EvaluationRun,
  ExceptionDetailResponse,
  ExceptionsListResponse,
  MemoryOperation,
  Proposal,
  SystemStatus,
} from "@/types/api";

export class ApiError extends Error {
  status: number;
  code: string;
  requestId?: string;

  constructor(status: number, code: string, message: string, requestId?: string) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

export interface AuthMeResponse {
  user: {
    id: string;
    email: string;
    full_name: string;
    mfa_enabled: boolean;
    mfa_verified: boolean;
  };
  active_organization: {
    id: string;
    name: string;
    role: string;
    approval_limit_paise: number;
  };
  memberships: Array<{
    org_id: string;
    org_name: string;
    role: string;
  }>;
}

function getCsrfCookie(): string {
  const match = document.cookie.match(/(?:^|;\s*)ll_csrf_token=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getCsrfCookie();
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }

  const res = await fetch(`/api/v1${path}`, {
    ...init,
    credentials: "include",
    headers,
  });
  if (!res.ok) {
    let parsed: ApiErrorEnvelope | null = null;
    try {
      parsed = (await res.json()) as ApiErrorEnvelope;
    } catch {
      // ignore parse failure
    }
    throw new ApiError(
      res.status,
      parsed?.error?.code ?? `HTTP_${res.status}`,
      parsed?.error?.message ?? `Request failed (${res.status})`,
      parsed?.error?.request_id
    );
  }
  return res.json() as Promise<T>;
}

export const api = {
  getMe: (signal?: AbortSignal) => request<AuthMeResponse>("/auth/me", { signal }),

  login: (body: { email: string; password: string; org_id?: string }) =>
    request<{
      user: {
        id: string;
        email: string;
        full_name: string;
        mfa_enabled: boolean;
        mfa_required_for_action: boolean;
      };
      organization: { id: string; name: string; role: string };
    }>("/auth/login", { method: "POST", body: JSON.stringify(body) }),

  registerOrg: (body: {
    organization_name: string;
    full_name: string;
    email: string;
    password: string;
  }) =>
    request<{
      user: { id: string; email: string; full_name: string };
      organization: { id: string; name: string; role: string };
      dev_email_verification_token?: string;
    }>("/auth/register-org", { method: "POST", body: JSON.stringify(body) }),

  logout: () => request<{ logged_out: boolean }>("/auth/logout", { method: "POST" }),
  logoutAll: () =>
    request<{ revoked_sessions: number }>("/auth/logout-all", { method: "POST" }),

  switchOrg: (org_id: string) =>
    request<{ organization: { id: string; name: string; role: string } }>(
      "/auth/switch-org",
      { method: "POST", body: JSON.stringify({ org_id }) }
    ),

  requestPasswordReset: (email: string) =>
    request<{ accepted: boolean; dev_reset_token?: string }>(
      "/auth/password-reset/request",
      { method: "POST", body: JSON.stringify({ email }) }
    ),

  confirmPasswordReset: (body: { token: string; new_password: string }) =>
    request<{ password_reset: boolean }>("/auth/password-reset/confirm", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  setupMfa: () =>
    request<{ secret: string; provisioning_uri: string; recovery_codes: string[] }>(
      "/auth/mfa/setup",
      { method: "POST" }
    ),

  enableMfa: (code: string) =>
    request<{ mfa_enabled: boolean; mfa_verified: boolean }>("/auth/mfa/enable", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),

  verifyMfa: (code: string) =>
    request<{ mfa_verified: boolean }>("/auth/mfa/verify", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),

  recoverMfa: (code: string) =>
    request<{ mfa_verified: boolean; remaining_recovery_codes: number }>("/auth/mfa/recover", {
      method: "POST",
      body: JSON.stringify({ code }),
    }),

  verifyEmail: (token: string) =>
    request<{ verified: boolean }>("/auth/verify-email", {
      method: "POST",
      body: JSON.stringify({ token }),
    }),

  listMembers: (signal?: AbortSignal) =>
    request<{
      members: Array<{
        id: string;
        user_id: string;
        email: string;
        full_name: string;
        role: string;
        approval_limit_paise: number;
        status: string;
      }>;
      pending_invitations: Array<{
        id: string;
        email: string;
        role: string;
        expires_at: string;
      }>;
    }>("/orgs/members", { signal }),

  createInvitation: (body: {
    email: string;
    role: string;
    approval_limit_paise: number;
  }) =>
    request<{ id: string; email: string; role: string; dev_invite_token?: string }>(
      "/orgs/invitations",
      { method: "POST", body: JSON.stringify(body) }
    ),

  acceptInvitation: (body: { token: string; full_name: string; password: string }) =>
    request<{ accepted: boolean; org_id: string; role: string }>(
      "/orgs/invitations/accept",
      { method: "POST", body: JSON.stringify(body) }
    ),

  updateMembership: (
    membershipId: string,
    body: { role?: string; approval_limit_paise?: number; status?: string }
  ) =>
    request<{ id: string; role: string; status: string }>(
      `/orgs/members/${encodeURIComponent(membershipId)}`,
      { method: "PATCH", body: JSON.stringify(body) }
    ),

  getSystemStatus: (signal?: AbortSignal) =>
    request<SystemStatus>("/system/status", { signal }),

  getOverview: (signal?: AbortSignal) =>
    request<{
      kpis: {
        open_exceptions: number;
        total_under_review_paise: number;
        urgent_cases: number;
        resolved_cases: number;
        pending_memory_sync: number;
      };
      category_breakdown: Array<{ type: string; count: number }>;
      recent_activity: AuditEvent[];
    }>("/overview", { signal }),

  listExceptions: (params: URLSearchParams, signal?: AbortSignal) =>
    request<ExceptionsListResponse>(`/exceptions?${params.toString()}`, { signal }),

  createException: (body: {
    vendor_id: string;
    invoice_number: string;
    po_id?: string | null;
    qty: number;
    unit_price_paise: number;
    extra_charge_paise: number;
    tax_paise: number;
    due_in_days: number;
  }) =>
    request<{ id: string; primary_type: string; status: string }>("/exceptions", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getExceptionDetail: (id: string, signal?: AbortSignal) =>
    request<ExceptionDetailResponse>(`/exceptions/${encodeURIComponent(id)}`, { signal }),

  proposeResolution: (
    id: string,
    body: { memory_mode: "on" | "off"; expected_version: number },
    signal?: AbortSignal
  ) =>
    request<Proposal>(`/exceptions/${encodeURIComponent(id)}/propose`, {
      method: "POST",
      body: JSON.stringify(body),
      signal,
    }),

  submitDecision: (
    id: string,
    body: {
      proposal_id: string | null;
      action: string;
      reason: string;
      expected_version: number;
    },
    idempotencyKey: string
  ) =>
    request<{
      decision: { id: string; action: string; reason: string };
      memory_operation: MemoryOperation;
      case_status: string;
      case_version: number;
    }>(`/exceptions/${encodeURIComponent(id)}/decision`, {
      method: "POST",
      headers: { "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(body),
    }),

  getCaseHistory: (id: string, signal?: AbortSignal) =>
    request<{ items: AuditEvent[] }>(`/exceptions/${encodeURIComponent(id)}/history`, {
      signal,
    }),

  getMemoryOperation: (opId: string, signal?: AbortSignal) =>
    request<MemoryOperation>(`/memory/operations/${encodeURIComponent(opId)}`, { signal }),

  retryMemoryOperation: (opId: string) =>
    request<MemoryOperation>(`/memory/operations/${encodeURIComponent(opId)}/retry`, {
      method: "POST",
    }),

  searchMemory: (query: string, signal?: AbortSignal) =>
    request<{
      hindsight_results: Array<Record<string, unknown>>;
      hindsight_degraded: boolean;
      hindsight_error: string | null;
      local_operations: MemoryOperation[];
    }>(`/memory/search?query=${encodeURIComponent(query)}`, { signal }),

  listActivity: (signal?: AbortSignal) =>
    request<{ items: AuditEvent[] }>("/activity", { signal }),

  listEvaluationRuns: (signal?: AbortSignal) =>
    request<{ items: EvaluationRun[] }>("/evaluation/runs", { signal }),

  createEvaluationRun: (body: { seed: number; max_cases: number }) =>
    request<EvaluationRun>("/evaluation/runs", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  getEvaluationRun: (runId: string, signal?: AbortSignal) =>
    request<{ run: EvaluationRun; results: EvaluationResultRow[] }>(
      `/evaluation/runs/${encodeURIComponent(runId)}`,
      { signal }
    ),
};
