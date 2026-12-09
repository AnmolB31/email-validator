import { apiRequest } from "./http";

export type CreditPack = {
  id: string;
  name: string;
  credits: number;
  price_usd?: number;
  price_per_1000_usd?: number;
  blurb?: string;
  popular?: boolean;
};

export type PlanInfo = {
  id: string;
  name: string;
  monthly_credits: number;
  price_usd?: number;
  /** Always 10 × the monthly price */
  annual_price_usd?: number;
  /** Cost per 1,000 checks; null for the free plan */
  price_per_1000_usd?: number | null;
  /** Keys of comparison rows this plan includes */
  includes?: string[];
  support?: string;
  blurb: string;
  popular?: boolean;
  features?: string[];
};

export type PlanId = "free" | "starter" | "growth" | "business" | "scale";

/** "Enterprise: Contact us" card — not an assignable plan */
export type EnterpriseOffer = {
  name: string;
  min_monthly_credits: number;
  contact_email: string | null;
  blurb: string;
  features: string[];
  includes?: string[];
  support?: string;
};

export type ComparisonRow = { key: string; label: string };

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
  /** Subscription credits inside balance; expire only after a cancellation */
  plan_credits?: number;
  plan_credits_expire_at?: string | null;
  /** Most email rows one bulk file may hold for this account */
  bulk_max_rows?: number;
  refund_unknown: boolean;
  prices: Record<string, number>;
  packs: CreditPack[];
  plans: PlanInfo[];
  enterprise?: EnterpriseOffer | null;
  comparison_rows?: ComparisonRow[];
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
  billing?: "monthly" | "annual";
}): Promise<AdminCreditGrantResponse> {
  return apiRequest("/api/v1/admin/credits/assign-plan", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export type EnterpriseVolume = "2.25M-5M" | "5M-10M" | "10M-25M" | "25M+" | "not_sure";

export const ENTERPRISE_VOLUMES: { value: EnterpriseVolume; label: string }[] = [
  { value: "2.25M-5M", label: "2.25M – 5M checks / month" },
  { value: "5M-10M", label: "5M – 10M checks / month" },
  { value: "10M-25M", label: "10M – 25M checks / month" },
  { value: "25M+", label: "More than 25M checks / month" },
  { value: "not_sure", label: "Not sure yet" },
];

export type EnterpriseInquiryInput = {
  name: string;
  email: string;
  company: string;
  monthly_volume: EnterpriseVolume;
  message?: string;
};

export type EnterpriseInquiry = EnterpriseInquiryInput & {
  id: number;
  user_id: number;
  message: string | null;
  created_at: string;
};

export async function submitEnterpriseInquiry(
  payload: EnterpriseInquiryInput,
): Promise<{ id: number; message: string }> {
  return apiRequest("/api/v1/credits/enterprise-inquiry", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function adminListEnterpriseInquiries(): Promise<{ items: EnterpriseInquiry[]; total: number }> {
  return apiRequest("/api/v1/admin/enterprise-inquiries");
}

export type FxRates = { base: "USD"; rates: Record<string, number>; updated_at: string | null };

/** Public: live USD exchange rates (cached by the server, refreshed daily). */
export async function fetchFxRates(): Promise<FxRates> {
  return apiRequest("/api/v1/credits/fx-rates");
}

/** One price an admin can set: a paid plan (monthly; annual is derived) or a pack. */
export type AdminPriceItem = {
  id: string;
  kind: "plan" | "pack";
  name: string;
  credits: number;
  price_usd: number;
  default_price_usd: number;
};

export type AdminPriceList = {
  items: AdminPriceItem[];
  /** Annual price = monthly × this */
  annual_months_charged: number;
  /** Seconds until every server shows a new price */
  cache_seconds: number;
};

export async function adminFetchPricing(): Promise<AdminPriceList> {
  return apiRequest("/api/v1/admin/pricing");
}

/** USD prices by item id; null puts an item back on its default price. */
export async function adminUpdatePricing(prices: Record<string, number | null>): Promise<AdminPriceList> {
  return apiRequest("/api/v1/admin/pricing", {
    method: "PUT",
    body: JSON.stringify({ prices }),
  });
}

/** Credits every account gets on sign-up and is topped back up to on the 1st (Free plan). */
export type AdminFreeCredits = {
  credits: number;
  default_credits: number;
  /** False = the server default applies */
  customized: boolean;
  cache_seconds: number;
};

export async function adminFetchFreeCredits(): Promise<AdminFreeCredits> {
  return apiRequest("/api/v1/admin/free-credits");
}

/** null goes back to the server default. */
export async function adminUpdateFreeCredits(credits: number | null): Promise<AdminFreeCredits> {
  return apiRequest("/api/v1/admin/free-credits", { method: "PUT", body: JSON.stringify({ credits }) });
}

export type PublicCatalog = Pick<CreditsMe, "refund_unknown" | "packs" | "plans" | "enterprise" | "comparison_rows">;

/** Plans and packs with current prices; no sign-in needed (the website's pricing). */
export async function fetchPublicCatalog(): Promise<PublicCatalog> {
  return apiRequest("/api/v1/credits/catalog");
}
