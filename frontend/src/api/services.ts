import type { StatsResponse, VerifyResponse } from "../types";
import { apiRequest } from "./http";

export type FinderCandidate = {
  email: string;
  pattern: string;
  status: string;
  /** high | medium | low */
  confidence?: string;
  /** Mail server accepted this exact mailbox on a non-catch-all domain */
  confirmed?: boolean;
  score: number;
  risk: string;
  syntax_valid: boolean;
  domain_valid: boolean;
  mx_valid: boolean;
  smtp_status: string;
  reason: string | null;
};

export type FinderResponse = {
  ok: boolean;
  domain: string;
  catch_all?: boolean;
  confirmed_count?: number;
  best_guess?: string | null;
  candidates: FinderCandidate[];
  note: string;
};

/** pass/found/enforced = good · warning/monitoring/not_found = attention ·
 *  missing/invalid/broken/null_mx = bad · unknown = lookup failed */
export type CheckState =
  | "pass"
  | "found"
  | "enforced"
  | "warning"
  | "monitoring"
  | "not_found"
  | "missing"
  | "invalid"
  | "broken"
  | "null_mx"
  | "invalid_selector"
  | "unknown";

export type ServerTestResponse = {
  domain: string;
  score: number;
  grade: string;
  /** false when a DNS lookup failed — the grade is then provisional */
  complete?: boolean;
  incomplete_checks?: string[];
  mx: {
    ok: boolean;
    state?: CheckState;
    hosts: Array<{ host: string; preference: number; resolves?: boolean | null }>;
    issues?: string[];
  };
  spf: {
    ok: boolean;
    state?: CheckState;
    records: string[];
    all?: string | null;
    dns_lookups?: number;
    issues?: string[];
  };
  dkim: {
    ok: boolean;
    state?: CheckState;
    selectors: Array<{
      selector: string;
      record: string;
      key_type?: string;
      key_bits?: number | null;
      revoked?: boolean;
    }>;
    checked_selectors?: string[];
    issues?: string[];
  };
  dmarc: {
    ok: boolean;
    state?: CheckState;
    records: string[];
    policy: Record<string, string | null>;
    effective_policy?: string | null;
    inherited_from?: string | null;
    issues?: string[];
  };
  issues: string[];
  checked_at?: string;
};

export type BlacklistResult = {
  zone: string;
  ip: string | null;
  type: "ip" | "domain";
  state: "listed" | "clean" | "unknown";
  detail: string | null;
};

export type BlacklistResponse = {
  target: string;
  ip: string | null;
  ips?: string[];
  resolved_from?: string | null;
  listed: Array<{ zone: string; codes: string; meaning?: string | null; ip?: string | null }>;
  clean: string[];
  unknown: string[];
  results?: BlacklistResult[];
  listed_count: number;
  /** false when at least one blocklist could not be queried */
  complete?: boolean;
  summary: string;
  notes?: string[];
  checked_at?: string;
};

export type DmarcResponse = {
  domain: string;
  present: boolean;
  valid?: boolean;
  state?: CheckState;
  policy: Record<string, string | null>;
  effective_policy?: string | null;
  inherited_from?: string | null;
  records: string[];
  issues?: string[];
  recommendations: string[];
  checked_at?: string;
};

export type ActivityTelemetry = {
  opens: number;
  clicks: number;
  replies: number;
  last_engagement_at: string | null;
  source: string;
};

export type ActivityResponse = {
  email: string;
  activity_score: number;
  band: string;
  signals: string[];
  recommendation?: string;
  method?: string;
  provider?: string;
  telemetry?: ActivityTelemetry | null;
  validation_status: string;
  validation_score: number;
  disclaimer: string;
};

export async function runServerTest(
  domain: string,
  dkimSelector?: string
): Promise<ServerTestResponse> {
  const body: Record<string, string> = { domain };
  if (dkimSelector && dkimSelector.trim()) body.dkim_selector = dkimSelector.trim();
  return apiRequest("/api/v1/services/server-test", {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function runDmarcCheck(domain: string): Promise<DmarcResponse> {
  return apiRequest("/api/v1/services/dmarc", {
    method: "POST",
    body: JSON.stringify({ domain }),
  });
}

export async function runBlacklistCheck(target: string): Promise<BlacklistResponse> {
  return apiRequest("/api/v1/services/blacklist", {
    method: "POST",
    body: JSON.stringify({ target }),
  });
}

export async function runEmailFinder(input: {
  first_name: string;
  last_name: string;
  domain: string;
}): Promise<FinderResponse> {
  return apiRequest("/api/v1/services/finder", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function runActivityEstimate(email: string): Promise<ActivityResponse> {
  return apiRequest("/api/v1/services/activity", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export async function verifyForScoring(email: string): Promise<VerifyResponse> {
  return apiRequest("/api/v1/services/scoring", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export async function fetchDeliverabilityStats(): Promise<StatsResponse> {
  return apiRequest("/api/v1/stats");
}
