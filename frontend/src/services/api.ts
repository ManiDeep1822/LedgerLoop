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

  // ERP-B Vendors
  listVendors: (params: { q?: string; status?: string; page?: number } = {}, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set("q", params.q);
    if (params.status) qs.set("status", params.status);
    if (params.page) qs.set("page", String(params.page));
    return request<{ items: Array<Record<string, unknown>>; total: number }>(`/vendors?${qs.toString()}`, {
      signal,
    });
  },
  createVendor: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/vendors", { method: "POST", body: JSON.stringify(body) }),
  getVendor: (id: string, signal?: AbortSignal) =>
    request<{
      vendor: Record<string, unknown>;
      bank_change_requests: Array<Record<string, unknown>>;
      documents: Array<Record<string, unknown>>;
      audit_events: Array<Record<string, unknown>>;
    }>(`/vendors/${encodeURIComponent(id)}`, { signal }),
  updateVendor: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/vendors/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  archiveVendor: (id: string) =>
    request<Record<string, unknown>>(`/vendors/${encodeURIComponent(id)}/archive`, { method: "POST" }),
  activateVendor: (id: string) =>
    request<Record<string, unknown>>(`/vendors/${encodeURIComponent(id)}/activate`, {
      method: "POST",
    }),
  requestBankChange: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/vendors/${encodeURIComponent(id)}/bank-change-requests`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  reviewBankChange: (vendorId: string, reqId: string, body: { decision: string; note?: string }) =>
    request<Record<string, unknown>>(
      `/vendors/${encodeURIComponent(vendorId)}/bank-change-requests/${encodeURIComponent(reqId)}/review`,
      { method: "POST", body: JSON.stringify(body) }
    ),

  // ERP-B Procurement (PO & GRN)
  listPurchaseOrders: (params: { status?: string; q?: string } = {}, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (params.status) qs.set("status", params.status);
    if (params.q) qs.set("q", params.q);
    return request<{ items: Array<Record<string, unknown>>; total: number }>(
      `/procurement/purchase-orders?${qs.toString()}`,
      { signal }
    );
  },
  createPurchaseOrder: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/procurement/purchase-orders", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getPurchaseOrder: (id: string, signal?: AbortSignal) =>
    request<{
      purchase_order: Record<string, unknown>;
      items: Array<Record<string, unknown>>;
      goods_receipts: Array<Record<string, unknown>>;
      documents: Array<Record<string, unknown>>;
      audit_events: Array<Record<string, unknown>>;
    }>(`/procurement/purchase-orders/${encodeURIComponent(id)}`, { signal }),
  issuePurchaseOrder: (id: string) =>
    request<Record<string, unknown>>(`/procurement/purchase-orders/${encodeURIComponent(id)}/issue`, {
      method: "POST",
    }),
  cancelPurchaseOrder: (id: string) =>
    request<Record<string, unknown>>(`/procurement/purchase-orders/${encodeURIComponent(id)}/cancel`, {
      method: "POST",
    }),
  listGoodsReceipts: (poId = "", signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>> }>(
      `/procurement/goods-receipts${poId ? `?po_id=${encodeURIComponent(poId)}` : ""}`,
      { signal }
    ),
  createGoodsReceipt: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/procurement/goods-receipts", {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // ERP-B Invoices
  listInvoices: (params: { q?: string; source_type?: string } = {}, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (params.q) qs.set("q", params.q);
    if (params.source_type) qs.set("source_type", params.source_type);
    return request<{ items: Array<Record<string, unknown>>; total: number }>(
      `/invoices?${qs.toString()}`,
      { signal }
    );
  },
  createManualInvoice: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/invoices", { method: "POST", body: JSON.stringify(body) }),
  getInvoice: (id: string, signal?: AbortSignal) =>
    request<{
      invoice: Record<string, unknown>;
      items: Array<Record<string, unknown>>;
      exception_case: Record<string, unknown> | null;
    }>(`/invoices/${encodeURIComponent(id)}`, { signal }),

  // ERP-B Documents & Extraction Verification
  listDocuments: (params: { pipeline_status?: string } = {}, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (params.pipeline_status) qs.set("pipeline_status", params.pipeline_status);
    return request<{ items: Array<Record<string, unknown>>; total: number }>(
      `/documents?${qs.toString()}`,
      { signal }
    );
  },
  uploadDocument: async (formData: FormData) => {
    const csrfMatch = document.cookie.match(/(?:^|;\s*)ll_csrf_token=([^;]+)/);
    const headers: Record<string, string> = {};
    if (csrfMatch) headers["X-CSRF-Token"] = decodeURIComponent(csrfMatch[1]);
    const res = await fetch("/api/v1/documents/upload", {
      method: "POST",
      credentials: "include",
      headers,
      body: formData,
    });
    if (!res.ok) {
      const errBody = await res.json().catch(() => null);
      throw new ApiError(res.status, errBody?.error?.code ?? "UPLOAD_FAILED", errBody?.error?.message ?? "Upload failed.");
    }
    return res.json() as Promise<{ document: Record<string, unknown>; duplicate_of: string | null }>;
  },
  getDocument: (id: string, signal?: AbortSignal) =>
    request<{
      document: Record<string, unknown>;
      versions: Array<Record<string, unknown>>;
      jobs: Array<Record<string, unknown>>;
      audit_events: Array<Record<string, unknown>>;
    }>(`/documents/${encodeURIComponent(id)}`, { signal }),
  verifyDocument: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/documents/${encodeURIComponent(id)}/verify`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  retryDocument: (id: string) =>
    request<Record<string, unknown>>(`/documents/${encodeURIComponent(id)}/retry`, { method: "POST" }),

  // ERP-C Deterministic Double-Entry Accounting
  listAccounts: (
    params: { account_type?: string; status?: string; postable_only?: boolean } = {},
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams();
    if (params.account_type) qs.set("account_type", params.account_type);
    if (params.status) qs.set("status", params.status);
    if (params.postable_only) qs.set("postable_only", "true");
    return request<{ items: Array<Record<string, unknown>> }>(
      `/accounting/accounts?${qs.toString()}`,
      { signal }
    );
  },
  bootstrapCoaTemplate: (template = "india_standard") =>
    request<{ created_count: number; items: Array<Record<string, unknown>> }>(
      "/accounting/accounts/bootstrap-template",
      { method: "POST", body: JSON.stringify({ template }) }
    ),
  createAccount: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/accounting/accounts", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateAccount: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/accounting/accounts/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteAccount: (id: string) =>
    request<{ deleted: boolean; id: string }>(`/accounting/accounts/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),

  listFiscalYears: (signal?: AbortSignal) =>
    request<{
      fiscal_years: Array<Record<string, unknown>>;
      periods: Array<Record<string, unknown>>;
    }>("/accounting/fiscal-years", { signal }),
  createFiscalYear: (body: Record<string, unknown>) =>
    request<{ fiscal_year: Record<string, unknown>; periods: Array<Record<string, unknown>> }>(
      "/accounting/fiscal-years",
      { method: "POST", body: JSON.stringify(body) }
    ),
  listPeriods: (status?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (status) qs.set("status", status);
    return request<{ items: Array<Record<string, unknown>> }>(
      `/accounting/periods?${qs.toString()}`,
      { signal }
    );
  },
  closePeriod: (id: string, reason?: string) =>
    request<Record<string, unknown>>(`/accounting/periods/${encodeURIComponent(id)}/close`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  reopenPeriod: (id: string, reason?: string) =>
    request<Record<string, unknown>>(`/accounting/periods/${encodeURIComponent(id)}/reopen`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),
  lockPeriod: (id: string, reason?: string) =>
    request<Record<string, unknown>>(`/accounting/periods/${encodeURIComponent(id)}/lock`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    }),

  listJournals: (
    params: { status?: string; period_id?: string; page?: number; page_size?: number } = {},
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams();
    if (params.status) qs.set("status", params.status);
    if (params.period_id) qs.set("period_id", params.period_id);
    if (params.page) qs.set("page", String(params.page));
    if (params.page_size) qs.set("page_size", String(params.page_size));
    return request<{ total: number; page: number; page_size: number; items: Array<Record<string, unknown>> }>(
      `/accounting/journals?${qs.toString()}`,
      { signal }
    );
  },
  createJournal: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/accounting/journals", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getJournal: (id: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/accounting/journals/${encodeURIComponent(id)}`, { signal }),
  updateJournal: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/accounting/journals/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  postJournal: (id: string, requireMakerChecker = false) =>
    request<Record<string, unknown>>(`/accounting/journals/${encodeURIComponent(id)}/post`, {
      method: "POST",
      body: JSON.stringify({ require_maker_checker: requireMakerChecker }),
    }),
  reverseJournal: (id: string, body: { reversal_date: string; period_id: string; description?: string }) =>
    request<{ original: Record<string, unknown>; reversal: Record<string, unknown> }>(
      `/accounting/journals/${encodeURIComponent(id)}/reverse`,
      { method: "POST", body: JSON.stringify(body) }
    ),

  getGeneralLedger: (
    params: { account_id: string; from_date?: string; to_date?: string; page?: number },
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams();
    qs.set("account_id", params.account_id);
    if (params.from_date) qs.set("from_date", params.from_date);
    if (params.to_date) qs.set("to_date", params.to_date);
    if (params.page) qs.set("page", String(params.page));
    return request<Record<string, unknown>>(`/accounting/ledger?${qs.toString()}`, { signal });
  },

  getTrialBalance: (
    params: { period_id?: string; from_date?: string; to_date?: string } = {},
    signal?: AbortSignal
  ) => {
    const qs = new URLSearchParams();
    if (params.period_id) qs.set("period_id", params.period_id);
    if (params.from_date) qs.set("from_date", params.from_date);
    if (params.to_date) qs.set("to_date", params.to_date);
    return request<Record<string, unknown>>(`/reports/trial-balance?${qs.toString()}`, { signal });
  },

  // ERP-D Versioned Indian Tax & Compliance
  getTaxOverview: (signal?: AbortSignal) =>
    request<Record<string, unknown>>("/tax/overview", { signal }),
  listTaxRegistrations: (signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>> }>("/tax/registrations", { signal }),
  createTaxRegistration: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/tax/registrations", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listTaxRules: (status?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (status) qs.set("status", status);
    return request<{
      items: Array<Record<string, unknown>>;
      regimes: Array<Record<string, unknown>>;
      categories: Array<Record<string, unknown>>;
      sources: Array<Record<string, unknown>>;
    }>(`/tax/rules?${qs.toString()}`, { signal });
  },
  getTaxRuleDetail: (id: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/tax/rules/${encodeURIComponent(id)}`, { signal }),
  bootstrapTaxRules: () =>
    request<{ regimes: number; rules: number }>("/tax/rules/bootstrap", { method: "POST" }),
  createTaxRule: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/tax/rules", { method: "POST", body: JSON.stringify(body) }),
  transitionTaxRule: (id: string, action: "review" | "activate" | "supersede") =>
    request<Record<string, unknown>>(`/tax/rules/${encodeURIComponent(id)}/${action}`, {
      method: "POST",
    }),
  listHsnSac: (signal?: AbortSignal) =>
    request<{ hsn: Array<Record<string, unknown>>; sac: Array<Record<string, unknown>> }>(
      "/tax/hsn-sac",
      { signal }
    ),
  listTaxCalculations: (params: { tax_domain?: string; invoice_id?: string } = {}, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (params.tax_domain) qs.set("tax_domain", params.tax_domain);
    if (params.invoice_id) qs.set("invoice_id", params.invoice_id);
    return request<{ items: Array<Record<string, unknown>> }>(`/tax/calculations?${qs.toString()}`, {
      signal,
    });
  },
  computeInvoiceGst: (invoiceId: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/tax/invoices/${encodeURIComponent(invoiceId)}/compute-gst`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  computeInvoiceTds: (invoiceId: string, body: Record<string, unknown>) =>
    request<{ calculation: Record<string, unknown>; deduction: Record<string, unknown> | null }>(
      `/tax/invoices/${encodeURIComponent(invoiceId)}/compute-tds`,
      { method: "POST", body: JSON.stringify(body) }
    ),
  listItc: (eligibilityStatus?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (eligibilityStatus) qs.set("eligibility_status", eligibilityStatus);
    return request<{ items: Array<Record<string, unknown>> }>(`/tax/itc?${qs.toString()}`, { signal });
  },
  updateItc: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/tax/itc/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  listTaxReconciliation: (signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>> }>("/tax/reconciliation", { signal }),
  importGstr2bCsv: (csvText: string, periodCode?: string) =>
    request<{ imported_count: number }>("/tax/reconciliation/gstr2b-import", {
      method: "POST",
      body: JSON.stringify({ csv_text: csvText, period_code: periodCode }),
    }),
  getGstReport: (signal?: AbortSignal) =>
    request<{ disclaimer: string; items: Array<Record<string, unknown>> }>("/reports/gst", { signal }),
  getTdsReport: (fiscalYear?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (fiscalYear) qs.set("fiscal_year", fiscalYear);
    return request<{ disclaimer: string; items: Array<Record<string, unknown>> }>(
      `/reports/tds?${qs.toString()}`,
      { signal }
    );
  },

  // ERP-E Approvals, AP Subledger & Payment Batches
  listApprovals: (status?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (status) qs.set("status", status);
    return request<{ items: Array<Record<string, unknown>> }>(`/approvals?${qs.toString()}`, {
      signal,
    });
  },
  getApprovalDetail: (id: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/approvals/${encodeURIComponent(id)}`, { signal }),
  submitInvoiceForApproval: (invoiceId: string) =>
    request<Record<string, unknown>>(`/approvals/invoices/${encodeURIComponent(invoiceId)}/submit`, {
      method: "POST",
    }),
  decideApproval: (instanceId: string, body: { decision: string; comment?: string }) =>
    request<Record<string, unknown>>(`/approvals/${encodeURIComponent(instanceId)}/decide`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listApprovalWorkflows: (signal?: AbortSignal) =>
    request<{
      workflows: Array<Record<string, unknown>>;
      versions: Array<Record<string, unknown>>;
    }>("/approval-workflows", { signal }),
  createApprovalWorkflow: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/approval-workflows", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listDelegations: (signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>> }>("/delegations", { signal }),
  createDelegation: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/delegations", { method: "POST", body: JSON.stringify(body) }),

  listPayables: (status?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (status) qs.set("status", status);
    return request<{ items: Array<Record<string, unknown>> }>(`/payables?${qs.toString()}`, {
      signal,
    });
  },
  getPayableDetail: (id: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/payables/${encodeURIComponent(id)}`, { signal }),
  getApAging: (signal?: AbortSignal) =>
    request<Record<string, unknown>>("/payables/aging", { signal }),
  getVendorStatement: (vendorId: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/vendors/${encodeURIComponent(vendorId)}/statement`, {
      signal,
    }),
  postInvoiceToGl: (
    invoiceId: string,
    body: { period_id: string; transaction_date: string; allow_synthetic_demo?: boolean }
  ) =>
    request<Record<string, unknown>>(`/invoices/${encodeURIComponent(invoiceId)}/post-to-gl`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getApReport: (signal?: AbortSignal) =>
    request<Record<string, unknown>>("/reports/accounts-payable", { signal }),

  listPaymentBatches: (status?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (status) qs.set("status", status);
    return request<{ items: Array<Record<string, unknown>> }>(`/payments?${qs.toString()}`, {
      signal,
    });
  },
  createPaymentBatch: (body: {
    currency: string;
    items: Array<{ payable_id: string; amount_paise: number }>;
  }) =>
    request<Record<string, unknown>>("/payments", { method: "POST", body: JSON.stringify(body) }),
  getPaymentBatchDetail: (id: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}`, { signal }),
  submitPaymentBatch: (id: string) =>
    request<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}/submit`, {
      method: "POST",
    }),
  authorizePaymentBatch: (id: string) =>
    request<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}/authorize`, {
      method: "POST",
    }),
  exportPaymentBatch: (id: string) =>
    request<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}/export`, {
      method: "POST",
    }),
  cancelPaymentBatch: (id: string) =>
    request<Record<string, unknown>>(`/payments/${encodeURIComponent(id)}/cancel`, {
      method: "POST",
    }),
  recordSettlement: (batchId: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/payments/${encodeURIComponent(batchId)}/settlements`, {
      method: "POST",
      body: JSON.stringify(body),
    }),

  // ERP-F: Customers, AR, Banking & Reconciliation
  listCustomers: (q?: string, status?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (q) qs.set("q", q);
    if (status) qs.set("status", status);
    return request<{ total: number; items: Array<Record<string, unknown>> }>(
      `/customers?${qs.toString()}`,
      { signal }
    );
  },
  createCustomer: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/customers", { method: "POST", body: JSON.stringify(body) }),
  getCustomer: (id: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/customers/${encodeURIComponent(id)}`, { signal }),
  archiveCustomer: (id: string) =>
    request<Record<string, unknown>>(`/customers/${encodeURIComponent(id)}/archive`, {
      method: "POST",
    }),
  getCustomerStatement: (id: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/customers/${encodeURIComponent(id)}/statement`, { signal }),

  listArInvoices: (signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>> }>("/ar/invoices", { signal }),
  createArInvoice: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/ar/invoices", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getArInvoice: (id: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/ar/invoices/${encodeURIComponent(id)}`, { signal }),
  computeArTax: (id: string, allowSynthetic = true) =>
    request<Record<string, unknown>>(`/ar/invoices/${encodeURIComponent(id)}/compute-tax`, {
      method: "POST",
      body: JSON.stringify({ allow_synthetic_demo: allowSynthetic }),
    }),
  approveArInvoice: (id: string) =>
    request<Record<string, unknown>>(`/ar/invoices/${encodeURIComponent(id)}/approve`, {
      method: "POST",
    }),
  recognizeArRevenue: (
    id: string,
    body: { period_id: string; transaction_date?: string; allow_synthetic_demo?: boolean }
  ) =>
    request<Record<string, unknown>>(`/ar/invoices/${encodeURIComponent(id)}/recognize-revenue`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listReceivables: (signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>> }>("/ar/receivables", { signal }),
  listReceipts: (signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>>; unapplied_credits_paise: number }>(
      "/ar/receipts",
      { signal }
    ),
  createReceipt: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/ar/receipts", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  reverseReceipt: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/ar/receipts/${encodeURIComponent(id)}/reverse`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getArAging: (signal?: AbortSignal) =>
    request<Record<string, unknown>>("/ar/aging", { signal }),
  getArReport: (signal?: AbortSignal) =>
    request<Record<string, unknown>>("/reports/accounts-receivable", { signal }),
  getArGlReconciliation: (signal?: AbortSignal) =>
    request<Record<string, unknown>>("/reports/ar-gl-reconciliation", { signal }),

  listBankAccounts: (signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>> }>("/banking/accounts", { signal }),
  createBankAccount: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/banking/accounts", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listBankStatements: (signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>> }>("/banking/statements", { signal }),
  getBankStatement: (id: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/banking/statements/${encodeURIComponent(id)}`, { signal }),
  importBankStatement: (formData: FormData) =>
    request<Record<string, unknown>>("/banking/statements/import", {
      method: "POST",
      body: formData,
    }),

  listReconWorkspace: (bankAccountId?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (bankAccountId) qs.set("bank_account_id", bankAccountId);
    return request<Record<string, unknown>>(`/reconciliation/lines?${qs.toString()}`, { signal });
  },
  getReconMatch: (id: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(`/reconciliation/matches/${encodeURIComponent(id)}`, {
      signal,
    }),
  runReconMatching: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/reconciliation/run", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  createManualMatch: (body: Record<string, unknown>) =>
    request<Record<string, unknown>>("/reconciliation/matches", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  confirmReconMatch: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/reconciliation/matches/${encodeURIComponent(id)}/confirm`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  rejectReconMatch: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/reconciliation/matches/${encodeURIComponent(id)}/reject`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  unmatchReconMatch: (id: string, body: Record<string, unknown>) =>
    request<Record<string, unknown>>(`/reconciliation/matches/${encodeURIComponent(id)}/unmatch`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getReconSummary: (signal?: AbortSignal) =>
    request<Record<string, unknown>>("/reconciliation/summary", { signal }),

  // ERP-G: Financial Reporting, Executive Dashboard & Hindsight Intelligence
  getExecutiveDashboard: (fromDate?: string, toDate?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (fromDate) qs.set("from_date", fromDate);
    if (toDate) qs.set("to_date", toDate);
    return request<Record<string, unknown>>(`/dashboard?${qs.toString()}`, { signal });
  },
  getBalanceSheet: (asOf?: string, compareAsOf?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (asOf) qs.set("as_of", asOf);
    if (compareAsOf) qs.set("compare_as_of", compareAsOf);
    return request<Record<string, unknown>>(`/reports/balance-sheet?${qs.toString()}`, { signal });
  },
  getProfitLoss: (fromDate?: string, toDate?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (fromDate) qs.set("from_date", fromDate);
    if (toDate) qs.set("to_date", toDate);
    return request<Record<string, unknown>>(`/reports/profit-loss?${qs.toString()}`, { signal });
  },
  getCashFlow: (fromDate?: string, toDate?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (fromDate) qs.set("from_date", fromDate);
    if (toDate) qs.set("to_date", toDate);
    return request<Record<string, unknown>>(`/reports/cash-flow?${qs.toString()}`, { signal });
  },
  getFinancialRatios: (asOf?: string, fromDate?: string, toDate?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (asOf) qs.set("as_of", asOf);
    if (fromDate) qs.set("from_date", fromDate);
    if (toDate) qs.set("to_date", toDate);
    return request<Record<string, unknown>>(`/reports/financial-ratios?${qs.toString()}`, { signal });
  },
  getAccountDrilldown: (accountId: string, signal?: AbortSignal) =>
    request<Record<string, unknown>>(
      `/reports/drilldown?account_id=${encodeURIComponent(accountId)}`,
      { signal }
    ),

  listMemoryEvents: (module?: string, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (module) qs.set("module", module);
    return request<{ items: Array<Record<string, unknown>> }>(`/memory/events?${qs.toString()}`, {
      signal,
    });
  },
  supersedeMemoryEvent: (id: string, body: { reason: string; replacement_decision?: string }) =>
    request<Record<string, unknown>>(`/memory/events/${encodeURIComponent(id)}/supersede`, {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getIntelligenceSummary: (signal?: AbortSignal) =>
    request<Record<string, unknown>>("/intelligence/summary", { signal }),
  getPolicyPrecedence: (policyVersion = "v1", signal?: AbortSignal) =>
    request<Record<string, unknown>>(
      `/intelligence/precedence?policy_version=${encodeURIComponent(policyVersion)}`,
      { signal }
    ),
  askFinancialAssistant: (body: { question: string; from_date?: string; to_date?: string }) =>
    request<Record<string, unknown>>("/intelligence/assistant/ask", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  listAssistantHistory: (signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>> }>("/intelligence/assistant/history", { signal }),
  listAnomalies: (signal?: AbortSignal) =>
    request<{ items: Array<Record<string, unknown>> }>("/intelligence/anomalies", { signal }),
  scanAnomalies: () =>
    request<Record<string, unknown>>("/intelligence/anomalies/scan", { method: "POST" }),
  reviewAnomaly: (id: string, status: "reviewed" | "dismissed") =>
    request<Record<string, unknown>>(`/intelligence/anomalies/${encodeURIComponent(id)}/review`, {
      method: "POST",
      body: JSON.stringify({ status }),
    }),
};
