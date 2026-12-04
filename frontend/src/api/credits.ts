import { apiRequest } from "./http";

export type CreditPack = {
  id: string;
  name: string;
  credits: number;
  price_usd?: number;
  per_credit_usd?: number;
  blurb?: string;
  popular?: boolean;
};

export type PlanInfo = {
  id: string;
  name: string;
  monthly_credits: number;
  price_usd?: number;
  blurb: string;
  popular?: boolean;
  features?: string[];
};

export type PlanId = "free" | "starter" | "growth" | "business";

export type ServiceCatalogItem = {
  id: string;
  name: string;
  group: string;
};

export type CreditsMe = {
  balance: number;
  plan: PlanId;
  plan_period_start: string | null;
  plan_period_days: number;
  refund_unknown: boolean;
  prices: Record<string, number>;
  packs: CreditPack[];
  plans: PlanInfo[];
  service_grants: Record<string, boolean>;
  service_catalog: ServiceCatalogItem[];
};

export type CreditLedgerItem = {
  id: number;
  delta: number;
  balance_after: number;
  reason: string;
  service_key: string | null;
  ref_id: string | null;
  created_at: string;
};

export type CreditLedgerResponse = {
  items: CreditLedgerItem[];
  total: number;
  page: number;
  page_size: number;
  balance: number;
};

export type AdminCreditGrantResponse = {
  user_id: number;
  balance: number;
  message: string;
  plan?: PlanId | null;
};

export async function fetchCreditsMe(): Promise<CreditsMe> {
  return apiRequest("/api/v1/credits/me");
}

export async function fetchCreditLedger(page = 1, pageSize = 20): Promise<CreditLedgerResponse> {
  return apiRequest(`/api/v1/credits/ledger?page=${page}&page_size=${pageSize}`);
}

export async function adminGrantCredits(payload: {
  user_id: number;
  amount: number;
  note?: string;
}): Promise<AdminCreditGrantResponse> {
  return apiRequest("/api/v1/admin/credits/grant", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function adminGrantPack(payload: {
  user_id: number;
  pack_id: string;
}): Promise<AdminCreditGrantResponse> {
  return apiRequest("/api/v1/admin/credits/grant-pack", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function adminAssignPlan(payload: {
  user_id: number;
  plan_id: PlanId;
  grant_credits?: boolean;
}): Promise<AdminCreditGrantResponse> {
  return apiRequest("/api/v1/admin/credits/assign-plan", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
