import { DragEvent, useCallback, useEffect, useRef, useState } from "react";
import { PageHeader } from "../components/PageHeader";
import {
  cancelBulkJob,
  createBulkJob,
  deleteBulkJob,
  downloadBulkResults,
  getBulkJob,
  getBulkPreview,
  listBulkJobs,
} from "../api/client";
import { ApiError } from "../api/http";
import { KpiGrid, KpiTile } from "../components/KpiTile";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { StatusBadge } from "../components/StatusBadge";
import { useCredits } from "../credits/CreditsContext";
import type {
  BulkJobStatusResponse,
  BulkPreviewRow,
  BulkResultStatus,
} from "../types";

const ACTIVE_JOB_KEY = "valimail.bulk.activeJob";
const POLL_MS = 2000;
const MAX_POLL_FAILURES = 5;
const ACCEPTED = [".csv", ".txt", ".xlsx"];
const TERMINAL = ["completed", "failed", "cancelled"];

const PHASE_LABELS: Record<string, string> = {
  pending: "Queued",
  queued: "Queued",
  running: "Starting",
  syntax: "Checking syntax",
  dns: "Resolving domains & MX",
  smtp: "Probing mail servers",
  writing: "Writing result files",
  done: "Finishing",
};

const TABS: { id: BulkResultStatus; label: string }[] = [
  { id: "valid", label: "Valid" },
  { id: "risky", label: "Risky" },
  { id: "invalid", label: "Invalid" },
  { id: "unknown", label: "Unknown" },
  { id: "all", label: "All" },
];

function fmtDuration(seconds?: number | null): string {
  if (seconds == null || !Number.isFinite(seconds)) return "—";
  const s = Math.max(0, Math.round(seconds));
  const m = Math.floor(s / 60);
  const r = s % 60;
  return m ? `${m}m ${String(r).padStart(2, "0")}s` : `${r}s`;
}

function pct(part: number, total: number): string {
  if (!total) return "0%";
  return `${((part / total) * 100).toFixed(1)}%`;
}

function baseName(filename: string): string {
  return filename.replace(/\.(csv|txt|xlsx)$/i, "");
}

export function BulkVerify() {
  const { outOfCredits, plan, bulkMaxRows, refresh: refreshCredits } = useCredits();
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [callbackUrl, setCallbackUrl] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [job, setJob] = useState<BulkJobStatusResponse | null>(null);
  const [recent, setRecent] = useState<BulkJobStatusResponse[]>([]);
  const [tab, setTab] = useState<BulkResultStatus>("valid");
  const [rows, setRows] = useState<BulkPreviewRow[]>([]);
  const [rowsTotal, setRowsTotal] = useState(0);
  const [rowsLoading, setRowsLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const pollRef = useRef<number | null>(null);
  const failuresRef = useRef(0);

  const stopPolling = useCallback(() => {
    if (pollRef.current) window.clearTimeout(pollRef.current);
    pollRef.current = null;
  }, []);

  const loadRecent = useCallback(async () => {
    try {
      setRecent(await listBulkJobs(8));
    } catch {
      /* non-critical */
    }
  }, []);

  const poll = useCallback(
    async (jobId: string) => {
      try {
        const status = await getBulkJob(jobId);
        failuresRef.current = 0;
        setJob(status);
        if (TERMINAL.includes(status.status)) {
          stopPolling();
          window.localStorage.removeItem(ACTIVE_JOB_KEY);
          void refreshCredits();
          void loadRecent();
          return;
        }
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) {
          stopPolling();
          window.localStorage.removeItem(ACTIVE_JOB_KEY);
          setJob(null);
          setError("That list is no longer available. Lists and results are kept for 2 days.");
          return;
        }
        failuresRef.current += 1;
        if (failuresRef.current >= MAX_POLL_FAILURES) {
          setError(
            (err instanceof Error ? err.message : "Lost connection") +
              " — the job keeps running on the server; reload this page to reconnect."
          );
          stopPolling();
          return;
        }
      }
      pollRef.current = window.setTimeout(() => void poll(jobId), POLL_MS);
    },
    [loadRecent, refreshCredits, stopPolling]
  );

  const startPolling = useCallback(
    (jobId: string) => {
      stopPolling();
      failuresRef.current = 0;
      window.localStorage.setItem(ACTIVE_JOB_KEY, jobId);
      void poll(jobId);
    },
    [poll, stopPolling]
  );

  // Resume an in-flight job after reload / navigation
  useEffect(() => {
    const saved = window.localStorage.getItem(ACTIVE_JOB_KEY);
    if (saved) startPolling(saved);
    void loadRecent();
    return () => stopPolling();
  }, [loadRecent, startPolling, stopPolling]);

  // Results table
  const jobId = job?.job_id;
  const ready = !!job?.download_ready;
  useEffect(() => {
    if (!jobId || !ready) {
      setRows([]);
      setRowsTotal(0);
      return;
    }
    let cancelled = false;
    setRowsLoading(true);
    getBulkPreview(jobId, tab, 50, 0)
      .then((res) => {
        if (cancelled) return;
        setRows(res.rows);
        setRowsTotal(res.total);
      })
      .catch((err) => !cancelled && setError(err instanceof Error ? err.message : "Preview failed"))
      .finally(() => !cancelled && setRowsLoading(false));
    return () => {
      cancelled = true;
    };
  }, [jobId, ready, tab]);

  async function loadMoreRows() {
    if (!job) return;
    setRowsLoading(true);
    try {
      const res = await getBulkPreview(job.job_id, tab, 100, rows.length);
      setRows((prev) => [...prev, ...res.rows]);
      setRowsTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Preview failed");
    } finally {
      setRowsLoading(false);
    }
  }

  function pickFile(selected: File | null) {
    if (selected && !ACCEPTED.some((ext) => selected.name.toLowerCase().endsWith(ext))) {
      setError("Only CSV, TXT or XLSX files are accepted");
      return;
    }
    setFile(selected);
    setError(null);
  }

  async function onStart() {
    if (!file || submitting || outOfCredits) return;
    setSubmitting(true);
    setError(null);
    setNotice(null);
    setJob(null);
    setTab("valid");
    try {
      const created = await createBulkJob(file, callbackUrl);
      setNotice(created.message);
      await refreshCredits();
      startPolling(created.job_id);
      setFile(null);
      if (inputRef.current) inputRef.current.value = "";
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
      await refreshCredits();
    } finally {
      setSubmitting(false);
    }
  }

  async function onCancel() {
    if (!job) return;
    setCancelling(true);
    try {
      setJob(await cancelBulkJob(job.job_id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Cancel failed");
    } finally {
      setCancelling(false);
    }
  }

  async function onDelete() {
    if (!job) return;
    if (!window.confirm("Delete this job, its uploaded list and all result files? This cannot be undone.")) {
      return;
    }
    try {
      await deleteBulkJob(job.job_id);
      setJob(null);
      setNotice("Job and files deleted.");
      void loadRecent();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  }

  function download(format: "csv" | "xlsx" | "zip", status: BulkResultStatus = "all") {
    if (!job) return;
    const stem = baseName(job.filename);
    const name =
      format !== "csv"
        ? `validated_${stem}.${format}`
        : status === "all"
          ? `validated_${stem}.csv`
          : `${status}_${stem}.csv`;
    void downloadBulkResults(job.job_id, name, { format, status }).catch((err) =>
      setError(err instanceof Error ? err.message : "Download failed")
    );
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const dropped = event.dataTransfer.files?.[0];
    if (dropped) pickFile(dropped);
  }

  const running = job ? ["pending", "running"].includes(job.status) : false;
  const phase = job ? PHASE_LABELS[job.phase || job.status] || job.phase || job.status : "";
  const tabCount = (id: BulkResultStatus): number | null => {
    if (!job) return null;
    if (id === "all") return job.processed;
    return job[`${id}_count` as const];
  };

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Bulk"
        title="Bulk verification"
        description={`Upload a CSV, TXT or Excel file with up to ${
          bulkMaxRows != null
            ? `${bulkMaxRows.toLocaleString("en-US")} emails${plan === "free" && bulkMaxRows < 50_000 ? " on the Free plan" : ""}`
            : plan === "free"
              ? "1,000 emails on the Free plan"
              : "50,000 emails"
        }. Duplicates are removed automatically and you can leave this page while it runs. Download your results within 2 days: after that they are gone.`}
      />

      <div
        className={["card p-6 transition", dragging ? "border-ink bg-accent-soft" : ""].join(" ")}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        <div className="flex flex-col items-center justify-center border border-dashed border-line bg-surface-soft px-6 py-10 text-center">
          <p className="font-display text-lg font-semibold text-ink">Drag & drop your list here</p>
          <p className="mt-1 text-sm text-ink-mute">CSV, TXT or XLSX</p>
          <button
            type="button"
            className="btn-secondary mt-4"
            onClick={() => inputRef.current?.click()}
          >
            Browse files
          </button>
          <input
            ref={inputRef}
            type="file"
            accept=".csv,.txt,.xlsx,text/csv,text/plain,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            className="hidden"
            onChange={(e) => pickFile(e.target.files?.[0] || null)}
          />
          {file ? (
            <p className="mt-4 text-sm font-medium text-accent-dark">
              Selected: {file.name} ({Math.max(1, Math.round(file.size / 1024))} KB)
            </p>
          ) : null}
        </div>

        <div className="mt-4 flex flex-wrap gap-3">
          <button
            type="button"
            className="btn-primary"
            disabled={!file || submitting || outOfCredits || running}
            onClick={onStart}
          >
            {submitting
              ? "Uploading..."
              : outOfCredits
                ? "Out of credits"
                : running
                  ? "A job is running"
                  : "Start verification"}
          </button>
          {file ? (
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                setFile(null);
                if (inputRef.current) inputRef.current.value = "";
              }}
            >
              Clear file
            </button>
          ) : null}
        </div>

        <div className="mt-4">
          <button
            type="button"
            className="text-xs text-ink-mute underline underline-offset-2 hover:text-ink"
            onClick={() => setShowAdvanced((v) => !v)}
          >
            {showAdvanced ? "Hide" : "Show"} advanced options
          </button>
          {showAdvanced ? (
            <div className="mt-2 max-w-xl">
              <label className="text-xs text-ink-mute" htmlFor="callback-url">
                Webhook URL (optional) — we POST a signed summary here when the job finishes
              </label>
              <input
                id="callback-url"
                className="input mt-1"
                placeholder="https://your-app.com/hooks/valimail"
                value={callbackUrl}
                onChange={(e) => setCallbackUrl(e.target.value)}
              />
            </div>
          ) : null}
        </div>

        {notice ? <p className="mt-4 text-sm text-ink-soft">{notice}</p> : null}
        {error ? (
          <p className="mt-4 alert alert-error">
            {error}
          </p>
        ) : null}
      </div>

      {job ? (
        <section className="card space-y-5 p-5 sm:p-6">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-sm text-ink-mute">Job</p>
              <p className="font-medium text-ink">{job.filename}</p>
              <p className="mt-1 font-mono text-xs text-ink-mute">{job.job_id}</p>
            </div>
            <div className="flex items-center gap-3">
              <StatusBadge status={job.status} />
              {running ? (
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={cancelling}
                  onClick={onCancel}
                >
                  {cancelling ? "Cancelling..." : "Cancel"}
                </button>
              ) : (
                <button type="button" className="btn-secondary" onClick={() => void onDelete()}>
                  Delete
                </button>
              )}
            </div>
          </div>

          <div>
            <div className="mb-2 flex flex-wrap justify-between gap-2 text-sm text-ink-soft">
              <span>
                {job.processed.toLocaleString()} / {job.total.toLocaleString()} processed
                {running ? ` · ${phase}` : ""}
              </span>
              <span>{job.progress_percent}%</span>
            </div>
            <div className="h-3 overflow-hidden bg-surface-soft">
              <div
                className="h-full bg-accent transition-all duration-500"
                style={{ width: `${job.progress_percent}%` }}
              />
            </div>
            <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-xs text-ink-mute">
              <span>Elapsed: {fmtDuration(job.elapsed_seconds)}</span>
              {job.rows_per_second ? <span>Speed: {job.rows_per_second} rows/s</span> : null}
              {running && job.eta_seconds != null ? (
                <span>Est. remaining: ~{fmtDuration(job.eta_seconds)}</span>
              ) : null}
            </div>
          </div>

          {running ? <LoadingSpinner label="Validating emails…" /> : null}

          <KpiGrid cols={4}>
            <KpiTile
              label="Valid"
              value={job.valid_count.toLocaleString()}
              hint={pct(job.valid_count, job.processed)}
              tone="good"
            />
            <KpiTile
              label="Invalid"
              value={job.invalid_count.toLocaleString()}
              hint={pct(job.invalid_count, job.processed)}
              tone="bad"
            />
            <KpiTile
              label="Risky"
              value={job.risky_count.toLocaleString()}
              hint={pct(job.risky_count, job.processed)}
              tone="warn"
            />
            <KpiTile
              label="Unknown"
              value={job.unknown_count.toLocaleString()}
              hint={pct(job.unknown_count, job.processed)}
            />
          </KpiGrid>

          {job.error_message ? (
            <p className="alert alert-error">
              {job.error_message}
            </p>
          ) : null}

          {job.download_ready ? (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-3">
                <button type="button" className="btn-primary" onClick={() => download("xlsx")}>
                  Download Excel (Summary + Valid / Risky / Invalid tabs)
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => download("csv", "valid")}
                >
                  Valid emails only (CSV)
                </button>
                <button type="button" className="btn-secondary" onClick={() => download("csv")}>
                  All results (CSV)
                </button>
                <button type="button" className="btn-secondary" onClick={() => download("zip")}>
                  ZIP (one CSV per status)
                </button>
              </div>
              <p className="text-xs text-ink-mute">
                Also as CSV:{" "}
                {(["risky", "invalid", "unknown"] as const).map((s, i) => (
                  <span key={s}>
                    {i ? " · " : ""}
                    <button
                      type="button"
                      className="underline underline-offset-2 hover:text-ink"
                      onClick={() => download("csv", s)}
                    >
                      {s}
                    </button>
                  </span>
                ))}
                . “Confidence: high” = mailbox confirmed by the mail server; “medium” = domain and
                MX verified but the provider (e.g. Gmail, Outlook) does not allow mailbox probing.
                Available until {new Date(job.expires_at).toLocaleString()}; download what you need before then.
              </p>
            </div>
          ) : null}

          {job.download_ready ? (
            <div className="border-t border-line pt-4">
              <div className="flex flex-wrap gap-2">
                {TABS.map((t) => (
                  <button
                    key={t.id}
                    type="button"
                    onClick={() => setTab(t.id)}
                    className={[
                      "rounded border px-3 py-1.5 text-sm font-medium transition",
                      tab === t.id
                        ? "border-accent bg-accent-soft text-accent-dark"
                        : "border-line text-ink-soft hover:border-ink",
                    ].join(" ")}
                  >
                    {t.label}
                    {tabCount(t.id) != null ? ` (${tabCount(t.id)!.toLocaleString()})` : ""}
                  </button>
                ))}
              </div>
              <div className="mt-3 overflow-x-auto">
                <table className="min-w-full text-left text-sm">
                  <thead className="text-xs uppercase tracking-wide text-ink-mute">
                    <tr>
                      <th className="px-3 py-2 font-semibold">Email</th>
                      <th className="px-3 py-2 font-semibold">Status</th>
                      <th className="px-3 py-2 font-semibold">Confidence</th>
                      <th className="px-3 py-2 font-semibold">Score</th>
                      <th className="px-3 py-2 font-semibold">Why</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((row, i) => (
                      <tr key={`${row.email}-${i}`} className="border-t border-line align-top">
                        <td className="px-3 py-2 font-medium text-ink">
                          {row.email}
                          {row.did_you_mean ? (
                            <p className="text-xs text-ink-mute">Did you mean {row.did_you_mean}?</p>
                          ) : null}
                        </td>
                        <td className="px-3 py-2">
                          <StatusBadge status={row.status} />
                        </td>
                        <td className="px-3 py-2 capitalize text-ink-soft">{row.confidence || "—"}</td>
                        <td className="px-3 py-2 text-ink-soft">{row.score}</td>
                        <td className="max-w-md px-3 py-2 text-xs text-ink-mute">
                          {row.sub_status ? (
                            <span className="font-medium text-ink-soft">
                              {row.sub_status.replace(/_/g, " ")}
                              {row.reason ? " — " : ""}
                            </span>
                          ) : null}
                          {row.reason}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!rowsLoading && rows.length === 0 ? (
                  <p className="px-3 py-6 text-sm text-ink-mute">No rows in this category.</p>
                ) : null}
                {rowsLoading ? (
                  <div className="p-3">
                    <LoadingSpinner label="Loading rows…" />
                  </div>
                ) : null}
              </div>
              {rows.length < rowsTotal && !rowsLoading ? (
                <div className="mt-3 flex items-center justify-between text-sm text-ink-mute">
                  <span>
                    Showing {rows.length.toLocaleString()} of {rowsTotal.toLocaleString()}
                  </span>
                  <button type="button" className="btn-secondary" onClick={loadMoreRows}>
                    Show more
                  </button>
                </div>
              ) : null}
            </div>
          ) : null}
        </section>
      ) : null}

      {recent.length ? (
        <section className="card p-5 sm:p-6">
          <p className="mb-3 text-sm font-semibold text-ink">Recent bulk jobs</p>
          <ul className="divide-y divide-[var(--line)]">
            {recent.map((r) => (
              <li key={r.job_id} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium text-ink">{r.filename}</p>
                  <p className="text-xs text-ink-mute">
                    {new Date(r.created_at).toLocaleString()} · {r.total.toLocaleString()} rows ·{" "}
                    {r.valid_count.toLocaleString()} valid · available until{" "}
                    {new Date(r.expires_at).toLocaleString()}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <StatusBadge status={r.status} />
                  <button
                    type="button"
                    className="btn-secondary"
                    onClick={() => {
                      setError(null);
                      setTab("valid");
                      if (TERMINAL.includes(r.status)) {
                        stopPolling();
                        setJob(r);
                      } else {
                        startPolling(r.job_id);
                      }
                    }}
                  >
                    Open
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
