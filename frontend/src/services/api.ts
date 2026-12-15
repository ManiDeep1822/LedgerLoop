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

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {}),
    },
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
