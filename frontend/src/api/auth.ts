import { ApiError, apiDownload, apiRequest, setStoredToken } from "./http";

export type UserRole = "admin" | "user";
export type UserPlan = "free" | "starter" | "growth" | "business" | "scale";

export type AuthUser = {
  id: number;
  email: string;
  username: string;
  full_name: string;
  role: UserRole;
  plan?: UserPlan;
  plan_period_start?: string | null;
  is_active: boolean;
  /** False until a new email/password account clicks its verification link */
  email_verified?: boolean;
  has_password?: boolean;
  google_linked?: boolean;
  /** Two-step sign-in with an authenticator app is on */
  mfa_enabled?: boolean;
  mfa_recovery_codes_left?: number;
  created_at: string;
  service_grants?: Record<string, boolean> | null;
};

export type TokenResponse = {
  access_token: string;
  token_type: string;
  user: AuthUser;
  /** One-time message, e.g. "account linked to Google" */
  notice?: string | null;
};

/** Password accepted; the account uses two-step sign-in, so a code comes next. */
export type MfaChallenge = { mfa_required: true; mfa_token: string };

export function isMfaChallenge<T extends object>(data: T | MfaChallenge): data is MfaChallenge {
  return (data as MfaChallenge).mfa_required === true;
}

export type AuthConfig = {
  google_client_id: string | null;
  password_reset_enabled: boolean;
  /** Cloudflare Turnstile site key; null = no CAPTCHA */
  turnstile_site_key?: string | null;
};

export type UsersListResponse = {
  items: AuthUser[];
  total: number;
};

export type AdminOverview = {
  total_users: number;
  active_users: number;
  admin_users: number;
  disabled_users: number;
  active_sessions: number;
  total_verifications: number;
  total_bulk_jobs: number;
  privacy_admin_can_view_all: boolean;
  database: string;
  app_version: string;
  environment: string;
};

export type AdminSession = {
  id: string;
  user_id: number;
  user_email: string;
  user_role: string;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  ip_address: string | null;
  /** "City, Region, Country" of ip_address, when known */
  location?: string | null;
  user_agent: string | null;
  is_active: boolean;
};

export type AdminUpload = {
  job_id: string;
  user_email: string;
  filename: string;
  status: string;
  total: number;
  created_at: string;
  expires_at: string;
  results_ready: boolean;
};

export type AdminSessionsResponse = {
  items: AdminSession[];
  total: number;
};

export async function login(
  email: string,
  password: string,
  captcha_token?: string | null
): Promise<TokenResponse | MfaChallenge> {
  const data = await apiRequest<TokenResponse | MfaChallenge>("/api/v1/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password, captcha_token }),
  });
  if (!isMfaChallenge(data)) setStoredToken(data.access_token);
  return data;
}

/** Second sign-in step: a code from the authenticator app, or a recovery code. */
export async function verifyMfa(mfa_token: string, code: string): Promise<TokenResponse> {
  const data = await apiRequest<TokenResponse>("/api/v1/auth/mfa/verify", {
    method: "POST",
    body: JSON.stringify({ mfa_token, code }),
  });
  setStoredToken(data.access_token);
  return data;
}

export type MfaSetup = { secret: string; otpauth_uri: string; qr_svg: string };

export function startMfaSetup(): Promise<MfaSetup> {
  return apiRequest("/api/v1/auth/mfa/setup", { method: "POST" });
}

export async function enableMfa(code: string): Promise<string[]> {
  const data = await apiRequest<{ recovery_codes: string[] }>("/api/v1/auth/mfa/enable", {
    method: "POST",
    body: JSON.stringify({ code }),
  });
  return data.recovery_codes;
}

export async function newRecoveryCodes(code: string): Promise<string[]> {
  const data = await apiRequest<{ recovery_codes: string[] }>("/api/v1/auth/mfa/recovery-codes", {
    method: "POST",
    body: JSON.stringify({ code }),
  });
  return data.recovery_codes;
}

export function disableMfa(code: string): Promise<AuthUser> {
  return apiRequest("/api/v1/auth/mfa/disable", { method: "POST", body: JSON.stringify({ code }) });
}

/** Admin: turn off a user's two-step sign-in (lost phone and recovery codes). */
export function adminResetMfa(userId: number): Promise<AuthUser> {
  return apiRequest(`/api/v1/admin/users/${userId}/mfa/reset`, { method: "POST" });
}

export async function register(
  email: string,
  username: string,
  password: string,
  full_name: string,
  captcha_token?: string | null
): Promise<TokenResponse> {
  const data = await apiRequest<TokenResponse>("/api/v1/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, username, password, full_name, captcha_token }),
  });
  setStoredToken(data.access_token);
  return data;
}

export async function fetchMe(): Promise<AuthUser> {
  return apiRequest<AuthUser>("/api/v1/auth/me");
}

export async function logoutServer(): Promise<void> {
  try {
    await apiRequest<void>("/api/v1/auth/logout", { method: "POST" });
  } catch {
    // Local logout still proceeds if network fails
  }
}

export async function fetchAdminOverview(): Promise<AdminOverview> {
  return apiRequest("/api/v1/admin/overview");
}

export type SmtpReadiness = {
  ready: boolean;
  checks: { id: string; label: string; ok: boolean; detail: string }[];
};

/** Live test: can this server get mailbox-level answers from mail servers? */
export async function fetchSmtpReadiness(): Promise<SmtpReadiness> {
  return apiRequest("/api/v1/admin/smtp-readiness");
}

export async function fetchAdminUploads(page: number): Promise<{ items: AdminUpload[]; total: number }> {
  return apiRequest(`/api/v1/admin/uploads?page=${page}`);
}

export async function downloadAdminUpload(upload: AdminUpload, file: "original" | "results"): Promise<void> {
  const name = upload.filename;
  await apiDownload(
    `/api/v1/admin/uploads/${upload.job_id}/download?file=${file}`,
    file === "original" ? name : `validated_${name.replace(/\.[^.]+$/, "")}.csv`
  );
}

export async function fetchAdminSessions(activeOnly = true): Promise<AdminSessionsResponse> {
  return apiRequest(`/api/v1/admin/sessions?active_only=${activeOnly}`);
}

export async function revokeAdminSession(sessionId: string): Promise<void> {
  await apiRequest(`/api/v1/admin/sessions/${sessionId}/revoke`, { method: "POST" });
}

export async function listUsers(page = 1, pageSize = 50): Promise<UsersListResponse> {
  return apiRequest(`/api/v1/admin/users?page=${page}&page_size=${pageSize}`);
}

export async function updateUser(
  userId: number,
  payload: Partial<{
    username: string;
    full_name: string;
    role: UserRole;
    is_active: boolean;
    password: string;
    email_verified: boolean;
  }>
): Promise<AuthUser> {
  return apiRequest(`/api/v1/admin/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export type DeletedUser = {
  id: number;
  former_user_id: number;
  email: string;
  username: string;
  full_name: string;
  role: UserRole;
  plan?: UserPlan;
  account_created_at?: string | null;
  deleted_at: string;
  deleted_by_admin_email?: string | null;
  reason?: string | null;
  verification_count: number;
  bulk_job_count: number;
  credits_spent: number;
  credits_granted: number;
  credits_refunded: number;
  balance_at_deletion: number;
  status_distribution?: Record<string, number>;
};

export type AdminDeleteUserResponse = {
  message: string;
  deleted: DeletedUser;
};

export async function deleteUser(
  userId: number,
  reason?: string
): Promise<AdminDeleteUserResponse> {
  const qs = reason?.trim() ? `?reason=${encodeURIComponent(reason.trim())}` : "";
  // Prefer POST alias — browsers CORS-preflight DELETE more often and some stacks block it
  try {
    return await apiRequest(`/api/v1/admin/users/${userId}/delete${qs}`, {
      method: "POST",
    });
  } catch (err) {
    if (err instanceof ApiError && (err.status === 404 || err.status === 405)) {
      return apiRequest(`/api/v1/admin/users/${userId}${qs}`, {
        method: "DELETE",
      });
    }
    throw err;
  }
}

export async function listDeletedUsers(page = 1, pageSize = 50): Promise<{
  items: DeletedUser[];
  total: number;
}> {
  return apiRequest(`/api/v1/admin/deleted-users?page=${page}&page_size=${pageSize}`);
}

export type ServiceCatalogItem = {
  id: string;
  name: string;
  group: string;
};

export type AdminServiceGrants = {
  user_id: number;
  email: string;
  grants: Record<string, boolean>;
  catalog: ServiceCatalogItem[];
};

export type AdminAnalyticsInsight = {
  severity: "info" | "positive" | "warning" | "critical";
  title: string;
  detail: string;
};

/** Money metrics in USD; rates cover the last `window_days` days. */
export type AdminRevenue = {
  window_days: number;
  mrr_usd: number;
  arr_usd: number;
  paying_customers: number;
  arpc_usd: number | null;
  churned_customers: number;
  churn_rate: number | null;
  converted_customers: number;
  conversion_rate: number | null;
  unused_prepaid_credits: number;
  checks: number;
  monthly_cost_usd: number | null;
  cost_per_1000_checks_usd: number | null;
  lowest_price_per_1000_usd: number;
};

export type AdminAnalytics = {
  total_users: number;
  end_users: number;
  deleted_users_total: number;
  users_ever: number;
  active_users_7d: number;
  new_users_14d: number;
  verifications_total: number;
  verifications_14d: number;
  bulk_jobs_total: number;
  bulk_jobs_14d: number;
  credits_spent_total: number;
  credits_granted_total: number;
  credits_refunded_total: number;
  credits_in_wallets: number;
  avg_credits_per_user: number;
  utilization_rate: number;
  paid_plan_percent: number;
  valid_rate: number;
  invalid_rate: number;
  risky_rate: number;
  unknown_rate: number;
  plan_distribution: Record<string, number>;
  status_distribution: Record<string, number>;
  activity_14d: Array<{
    date: string;
    valid: number;
    invalid: number;
    risky: number;
    unknown: number;
    total: number;
  }>;
  credits_burn_14d: Array<{
    date: string;
    spent: number;
    granted: number;
  }>;
  top_services: Array<{ service: string; count: number; credits?: number }>;
  recent_deletions: DeletedUser[];
  insights: AdminAnalyticsInsight[];
  revenue: AdminRevenue;
};

export type AdminQueryResponse = {
  query: string;
  matched: boolean;
  message: string | null;
  result: {
    user: AuthUser;
    balance: number;
    grants: Record<string, boolean>;
    verification_count: number;
    bulk_job_count: number;
    recent_ledger: Array<{
      id: number;
      delta: number;
      balance_after: number;
      reason: string;
      service_key: string | null;
      created_at: string;
    }>;
  } | null;
};

export async function fetchUserServices(userId: number): Promise<AdminServiceGrants> {
  return apiRequest(`/api/v1/admin/users/${userId}/services`);
}

export async function updateUserServices(
  userId: number,
  grants: Record<string, boolean>
): Promise<AdminServiceGrants> {
  return apiRequest(`/api/v1/admin/users/${userId}/services`, {
    method: "PUT",
    body: JSON.stringify({ grants }),
  });
}

export async function fetchAdminAnalytics(): Promise<AdminAnalytics> {
  return apiRequest("/api/v1/admin/analytics");
}

export async function adminQueryUser(q: string): Promise<AdminQueryResponse> {
  return apiRequest(`/api/v1/admin/queries/user?q=${encodeURIComponent(q)}`);
}

// ---------------------------------------------------------------------------
// Sign in with Google · forgot / reset password
// ---------------------------------------------------------------------------

let authConfigPromise: Promise<AuthConfig> | null = null;

/** Public sign-in options (cached for the page lifetime). */
export function fetchAuthConfig(): Promise<AuthConfig> {
  if (!authConfigPromise) {
    authConfigPromise = apiRequest<AuthConfig>("/api/v1/auth/config").catch((err) => {
      authConfigPromise = null; // retry next time
      throw err;
    });
  }
  return authConfigPromise;
}

export async function googleSignIn(credential: string): Promise<TokenResponse | MfaChallenge> {
  const data = await apiRequest<TokenResponse | MfaChallenge>("/api/v1/auth/google", {
    method: "POST",
    body: JSON.stringify({ credential }),
  });
  if (!isMfaChallenge(data)) setStoredToken(data.access_token);
  return data;
}

export async function requestPasswordReset(email: string, captcha_token?: string | null): Promise<string> {
  const data = await apiRequest<{ message: string }>("/api/v1/auth/forgot-password", {
    method: "POST",
    body: JSON.stringify({ email, captcha_token }),
  });
  return data.message;
}

export async function verifyResetToken(token: string): Promise<void> {
  await apiRequest("/api/v1/auth/reset-password/verify", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

export async function resetPassword(token: string, password: string): Promise<string> {
  const data = await apiRequest<{ message: string }>("/api/v1/auth/reset-password", {
    method: "POST",
    body: JSON.stringify({ token, password }),
  });
  return data.message;
}

export async function confirmEmail(token: string): Promise<AuthUser> {
  return apiRequest<AuthUser>("/api/v1/auth/verify-email", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

export async function resendVerificationEmail(): Promise<string> {
  const data = await apiRequest<{ message: string }>("/api/v1/auth/resend-verification", {
    method: "POST",
  });
  return data.message;
}
