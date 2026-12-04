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
