import type {
  BulkJobCreateResponse,
  BulkJobStatusResponse,
  BulkPreviewResponse,
  BulkResultStatus,
  HistoryResponse,
  StatsResponse,
  VerifyResponse,
} from "../types";
import { apiDownload, apiRequest, getApiBase } from "./http";

export { getApiBase };

export async function verifyEmail(email: string): Promise<VerifyResponse> {
  return apiRequest<VerifyResponse>("/api/v1/verify", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export async function getStats(): Promise<StatsResponse> {
  return apiRequest<StatsResponse>("/api/v1/stats");
}

export async function getHistory(params: {
  page?: number;
  page_size?: number;
  search?: string;
  status?: string;
}): Promise<HistoryResponse> {
  const query = new URLSearchParams();
  if (params.page) query.set("page", String(params.page));
  if (params.page_size) query.set("page_size", String(params.page_size));
  if (params.search) query.set("search", params.search);
  if (params.status) query.set("status", params.status);
  const qs = query.toString();
  return apiRequest<HistoryResponse>(`/api/v1/history${qs ? `?${qs}` : ""}`);
}

export async function createBulkJob(
  file: File,
  callbackUrl?: string
): Promise<BulkJobCreateResponse> {
  const form = new FormData();
  form.append("file", file);
  if (callbackUrl && callbackUrl.trim()) form.append("callback_url", callbackUrl.trim());
  return apiRequest<BulkJobCreateResponse>("/api/v1/bulk", {
    method: "POST",
    body: form,
  });
}

export async function getBulkJob(jobId: string): Promise<BulkJobStatusResponse> {
  return apiRequest<BulkJobStatusResponse>(`/api/v1/bulk/${jobId}`);
}

export async function listBulkJobs(limit = 10): Promise<BulkJobStatusResponse[]> {
  return apiRequest<BulkJobStatusResponse[]>(`/api/v1/bulk?limit=${limit}`);
}

export async function deleteBulkJob(jobId: string): Promise<void> {
  await apiRequest<void>(`/api/v1/bulk/${jobId}`, { method: "DELETE" });
}

export async function cancelBulkJob(jobId: string): Promise<BulkJobStatusResponse> {
  return apiRequest<BulkJobStatusResponse>(`/api/v1/bulk/${jobId}/cancel`, { method: "POST" });
}

export async function getBulkPreview(
  jobId: string,
  status: BulkResultStatus = "all",
  limit = 50,
  offset = 0
): Promise<BulkPreviewResponse> {
  const qs = new URLSearchParams({ status, limit: String(limit), offset: String(offset) });
  return apiRequest<BulkPreviewResponse>(`/api/v1/bulk/${jobId}/preview?${qs}`);
}

export async function downloadBulkResults(
  jobId: string,
  filename: string,
  options: { format?: "csv" | "xlsx" | "zip"; status?: BulkResultStatus } = {}
): Promise<void> {
  const qs = new URLSearchParams();
  if (options.format && options.format !== "csv") qs.set("format", options.format);
  if (options.status && options.status !== "all") qs.set("status", options.status);
  const suffix = qs.toString() ? `?${qs}` : "";
  await apiDownload(`/api/v1/bulk/${jobId}/download${suffix}`, filename);
}

/** @deprecated Prefer downloadBulkResults — bare URLs cannot send auth headers */
export function getBulkDownloadUrl(jobId: string): string {
  return `${getApiBase()}/api/v1/bulk/${jobId}/download`;
}

export async function checkHealth(): Promise<{
  status: string;
  smtp_check_enabled: boolean;
  database?: string;
  database_ok?: boolean;
}> {
  return apiRequest("/health");
}

/** From the link in a newsletter email: e = address, t = its signed token. */
export async function unsubscribeNewsletter(e: string, t: string): Promise<string> {
  const data = await apiRequest<{ message: string }>(
    `/api/v1/newsletter/unsubscribe?${new URLSearchParams({ e, t }).toString()}`,
    { method: "POST" }
  );
  return data.message;
}

export async function subscribeNewsletter(email: string): Promise<string> {
  const data = await apiRequest<{ message: string }>("/api/v1/newsletter", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
  return data.message;
}
