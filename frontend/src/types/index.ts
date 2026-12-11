export type VerificationStatus = "valid" | "invalid" | "risky" | "unknown";
export type RiskLevel = "low" | "medium" | "high" | "unknown";

export interface CheckStatus {
  status: string;
  reason: string | null;
}

export interface MxCheck {
  status: string;
  hosts: Array<{ host: string; preference: number }>;
  reason?: string | null;
}

export interface VerificationChecks {
  syntax: CheckStatus;
  domain: CheckStatus;
  mx: MxCheck;
  disposable: { value: boolean };
  role_based: { value: boolean; prefix: string | null };
  smtp: { status: string; reason: string | null; confident: boolean };
  catch_all: { value: boolean | null; reason: string | null };
}

export interface VerificationGate {
  id: string;
  label: string;
  required: boolean;
  passed: boolean;
  state: "pass" | "fail" | "unknown";
  detail: string;
}

export interface VerifyResponse {
  email: string;
  normalized_email: string | null;
  status: VerificationStatus;
  sub_status: string | null;
  score: number;
  risk: RiskLevel;
  send_recommendation: "safe_to_send" | "do_not_send" | "caution";
  confidence?: "high" | "medium" | "low";
  free_email: boolean;
  did_you_mean: string | null;
  account: string | null;
  domain: string | null;
  domain_age_days: number | null;
  smtp_provider: string | null;
  mx_found: boolean;
  mx_record: string | null;
  firstname: string | null;
  lastname: string | null;
  checks: VerificationChecks;
  score_reasons: string[];
  verification_gates: VerificationGate[];
  verified_at: string;
}

export interface HistoryItem {
  id: number;
  email: string;
  normalized_email: string | null;
  status: string;
  score: number;
  risk: string;
  syntax_valid: boolean;
  domain_valid: boolean;
  mx_valid: boolean;
  disposable: boolean;
  role_based: boolean;
  smtp_status: string;
  catch_all: boolean | null;
  reason: string | null;
  created_at: string;
}

export interface HistoryResponse {
  items: HistoryItem[];
  total: number;
  page: number;
  page_size: number;
}

export interface StatsResponse {
  total_verified: number;
  valid_count: number;
  invalid_count: number;
  risky_count: number;
  unknown_count: number;
  valid_percent: number;
  invalid_percent: number;
  risky_percent: number;
  unknown_percent: number;
  list_health_score: number;
  list_health_label: string;
  recent: HistoryItem[];
  activity: Array<{
    date: string;
    valid: number;
    invalid: number;
    risky: number;
    unknown: number;
    total: number;
  }>;
}

export interface BulkJobCreateResponse {
  job_id: string;
  status: string;
  total: number;
  unique_total?: number;
  duplicates_removed?: number;
  message: string;
}

export interface BulkJobStatusResponse {
  job_id: string;
  filename: string;
  status: string;
  total: number;
  processed: number;
  valid_count: number;
  invalid_count: number;
  risky_count: number;
  unknown_count: number;
  progress_percent: number;
  phase?: string | null;
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
  expires_at: string;
  elapsed_seconds?: number | null;
  rows_per_second?: number | null;
  eta_seconds?: number | null;
  download_ready: boolean;
  xlsx_ready?: boolean;
}

export type BulkResultStatus = "all" | "valid" | "invalid" | "risky" | "unknown";

export interface BulkPreviewRow {
  email: string;
  status: string;
  confidence: string;
  score: number;
  sub_status: string;
  reason: string;
  did_you_mean: string;
}

export interface BulkPreviewResponse {
  job_id: string;
  status: string;
  total: number;
  rows: BulkPreviewRow[];
}
