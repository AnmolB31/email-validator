import type { StatsResponse, VerifyResponse } from "../types";
import { apiRequest } from "./http";

export type FinderCandidate = {
  email: string;
  pattern: string;
  status: string;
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
  candidates: FinderCandidate[];
  note: string;
};

export type ServerTestResponse = {
  domain: string;
  score: number;
  grade: string;
  mx: { ok: boolean; hosts: Array<{ host: string; preference: number }> };
  spf: { ok: boolean; records: string[] };
  dkim: { ok: boolean; selectors: Array<{ selector: string; record: string }> };
  dmarc: {
    ok: boolean;
    records: string[];
    policy: Record<string, string | null>;
  };
  issues: string[];
};

export type BlacklistResponse = {
  target: string;
  ip: string | null;
  resolved_from?: string | null;
  listed: Array<{ zone: string; codes: string }>;
  clean: string[];
  unknown: string[];
  listed_count: number;
  summary: string;
};

export type DmarcResponse = {
  domain: string;
  present: boolean;
  policy: Record<string, string | null>;
  records: string[];
  recommendations: string[];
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

export async function runServerTest(domain: string): Promise<ServerTestResponse> {
  return apiRequest("/api/v1/services/server-test", {
    method: "POST",
    body: JSON.stringify({ domain }),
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
