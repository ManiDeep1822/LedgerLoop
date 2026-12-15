export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    request_id: string;
  };
}

export interface SystemStatus {
  environment: string;
  timestamp: string;
  database: { status: string; detail: string };
  memory: { status: string; detail: string };
  model: { status: string; detail: string };
}

export interface ExceptionListItem {
  id: string;
  vendor_id: string;
  vendor_name: string;
  invoice_id: string;
  invoice_number: string;
  po_id: string | null;
  primary_type: string;
  severity: "low" | "medium" | "high";
  status: "open" | "under_review" | "awaiting_information" | "escalated" | "resolved";
  total_paise: number;
  variance_display?: string;
  due_date: string;
  updated_at: string;
  version: number;
  finding_count: number;
}

export interface ExceptionsListResponse {
  items: ExceptionListItem[];
  total: number;
  page: number;
  page_size: number;
  vendors: Array<{ id: string; name: string }>;
}

export interface MatcherFinding {
  finding_type: string;
  field: string;
  line_ref: string | null;
  expected: string;
  observed: string;
  delta: string;
  severity: string;
  message: string;
}

export interface EvidenceItem {
  memory_id: string;
  source_case_id: string;
  vendor_id: string;
  exception_type: string;
  decision_action: string;
  reason: string;
  date: string;
  policy_version: string;
  verified_outcome: string | null;
  applicable: boolean;
  superseded?: boolean;
}

export interface Proposal {
  id: string;
  case_id: string;
  model: string;
  memory_mode: "on" | "off";
  raw_action: string;
  final_action: string;
  rationale: string;
  cited_memory_ids_json: string[];
  evidence_status: string;
  compliance_flags_json: string[];
  safety_flags_json: string[];
  retrieved_evidence_json: EvidenceItem[];
  gate_overridden: boolean;
  created_at: string;
}

export interface MemoryOperation {
  id: string;
  decision_id: string;
  case_id: string;
  bank_id: string;
  document_id: string;
  status: "pending" | "processing" | "synchronized" | "failed" | "superseded";
  provider_operation_id: string | null;
  retry_count: number;
  last_error: string | null;
  created_at: string;
  updated_at: string;
}

export interface Decision {
  id: string;
  case_id: string;
  proposal_id: string | null;
  reviewer_id: string;
  policy_version: string;
  action: string;
  reason: string;
  verified_outcome: string | null;
  created_at: string;
}

export interface ExceptionDetailResponse {
  case: {
    id: string;
    primary_type: string;
    severity: string;
    status: string;
    version: number;
    findings: MatcherFinding[];
    created_at: string;
    updated_at: string;
  };
  vendor: {
    id: string;
    name: string;
    registration_status: string;
    written_terms: string;
    active: boolean;
  };
  invoice: {
    id: string;
    invoice_number: string;
    invoice_date: string;
    due_date: string;
    subtotal_paise: number;
    tax_paise: number;
    total_paise: number;
    items: Array<{
      id: string;
      line_ref: string;
      description: string;
      qty: number;
      unit_price_paise: number;
      extra_charge_paise: number;
      tax_paise: number;
    }>;
  };
  po: {
    id: string;
    total_paise: number;
    items: Array<{
      id: string;
      line_ref: string;
      description: string;
      ordered_qty: number;
      unit_price_paise: number;
    }>;
  } | null;
  grn: {
    count: number;
    items: Array<{
      id: string;
      line_ref: string;
      received_qty: number;
    }>;
  };
  policy: {
    version: string;
    rate_tolerance_bps: number;
    extra_charge_limit_paise: number;
    require_grn: boolean;
  } | null;
  latest_proposal: Proposal | null;
  decisions: Decision[];
  latest_memory_operation: MemoryOperation | null;
}

export interface AuditEvent {
  id: string;
  case_id: string;
  event_type: string;
  actor: string;
  payload_json: Record<string, unknown>;
  created_at: string;
}

export interface RoundMetric {
  round: number;
  label: string;
  sample_count: number;
  off_accuracy_pct: number;
  on_accuracy_pct: number;
}

export interface EvaluationRun {
  id: string;
  seed: number;
  dataset_version: string;
  model: string;
  bank_id: string;
  status: string;
  metrics_json: {
    total_cases?: number;
    off_accuracy_pct?: number;
    on_accuracy_pct?: number;
    memory_uplift_pp?: number;
    abstention_rate_pct?: number;
    citation_validity_pct?: number | null;
    evidence_coverage_pct?: number;
    unsafe_outcomes?: number;
    blocked_raw_proposals?: number;
    incorrect_high_confidence?: number;
    degraded_trials?: number;
    avg_latency_ms?: number;
    round_metrics?: RoundMetric[];
  };
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface EvaluationResultRow {
  id: string;
  run_id: string;
  round_num: number;
  case_id: string;
  is_held_out: boolean;
  expected_action: string;
  off_action: string | null;
  on_action: string | null;
  off_correct: boolean;
  on_correct: boolean;
  on_evidence_count: number;
  on_evidence_status: string | null;
  citation_valid_count: number;
  citation_total_count: number;
  safety_json: { gate_overridden?: boolean; safety_flags?: string[] };
  latency_ms: number;
  degraded: boolean;
}
