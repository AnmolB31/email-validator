import type { AuthUser } from "./auth";
import { apiRequest } from "./http";

export interface ApiKeyInfo {
  id: number;
  name: string;
  prefix: string;
  created_at: string;
  last_used_at: string | null;
  revoked: boolean;
}

export interface ApiKeyCreated extends ApiKeyInfo {
  key: string;
  note: string;
}

export interface AddressRuleInfo {
  id: number;
  value: string;
  kind: "allow" | "block";
  target: "email" | "domain";
  created_at: string;
}

export const listApiKeys = () => apiRequest<ApiKeyInfo[]>("/api/v1/account/api-keys");

export const createApiKey = (name: string) =>
  apiRequest<ApiKeyCreated>("/api/v1/account/api-keys", {
    method: "POST",
    body: JSON.stringify({ name }),
  });

export const revokeApiKey = (id: number) =>
  apiRequest<void>(`/api/v1/account/api-keys/${id}`, { method: "DELETE" });

export const listRules = () => apiRequest<AddressRuleInfo[]>("/api/v1/account/rules");

export const addRule = (value: string, kind: "allow" | "block") =>
  apiRequest<AddressRuleInfo>("/api/v1/account/rules", {
    method: "POST",
    body: JSON.stringify({ value, kind }),
  });

export const deleteRule = (id: number) =>
  apiRequest<void>(`/api/v1/account/rules/${id}`, { method: "DELETE" });

// --- Delivery results (bounces and deliveries from the customer's own mail) --

export interface DeliveryCounts {
  delivered: number;
  hard_bounce: number;
}

export const getDeliveryResults = () =>
  apiRequest<DeliveryCounts>("/api/v1/account/delivery-results");

export const addDeliveryResults = (emails: string[], result: "delivered" | "hard_bounce") =>
  apiRequest<DeliveryCounts & { saved: number; ignored: number }>("/api/v1/account/delivery-results", {
    method: "POST",
    body: JSON.stringify({ results: emails.map((email) => ({ email, result })) }),
  });

export const clearDeliveryResults = () =>
  apiRequest<void>("/api/v1/account/delivery-results", { method: "DELETE" });

// --- Account settings (profile, email, password, security history) ----------


export interface AccountEvent {
  event_type: string;
  detail: string | null;
  ip_address: string | null;
  /** "City, Region, Country" of ip_address, when known */
  location?: string | null;
  created_at: string;
}

export interface AccountProfile {
  user: AuthUser;
  /** New address waiting for its confirmation link to be opened */
  pending_email: string | null;
  pending_email_expires_at: string | null;
  password_changed_at: string | null;
  last_login_at: string | null;
  events: AccountEvent[];
}

export const getAccountProfile = () => apiRequest<AccountProfile>("/api/v1/account/profile");

export const updateAccountProfile = (changes: { username?: string; full_name?: string }) =>
  apiRequest<AccountProfile>("/api/v1/account/profile", {
    method: "PATCH",
    body: JSON.stringify(changes),
  });

export const changeAccountPassword = (current_password: string | null, new_password: string) =>
  apiRequest<{ message: string }>("/api/v1/account/password", {
    method: "POST",
    body: JSON.stringify({ current_password, new_password }),
  });

export const requestEmailChange = (new_email: string, current_password: string | null) =>
  apiRequest<AccountProfile>("/api/v1/account/email", {
    method: "POST",
    body: JSON.stringify({ new_email, current_password }),
  });

export const resendEmailChange = () =>
  apiRequest<AccountProfile>("/api/v1/account/email/resend", { method: "POST" });

export const cancelEmailChange = () =>
  apiRequest<AccountProfile>("/api/v1/account/email/pending", { method: "DELETE" });
