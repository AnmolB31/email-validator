import { FormEvent, useEffect, useState } from "react";
import { PageHeader } from "../components/PageHeader";
import { getHistory } from "../api/client";
import { EmptyState } from "../components/EmptyState";
import { LoadingSpinner } from "../components/LoadingSpinner";
import { StatusBadge } from "../components/StatusBadge";
import type { HistoryItem } from "../types";

export function History() {
  const [items, setItems] = useState<HistoryItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const pageSize = 15;

  async function load(nextPage = page, nextSearch = search, nextStatus = status) {
    setLoading(true);
    setError(null);
    try {
      const data = await getHistory({
        page: nextPage,
        page_size: pageSize,
        search: nextSearch || undefined,
        status: nextStatus || undefined,
      });
      setItems(data.items);
      setTotal(data.total);
      setPage(data.page);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load history");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load(1, "", "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function onFilter(event: FormEvent) {
    event.preventDefault();
    void load(1, search, status);
  }

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="History"
        title="Verification history"
        description="Every single and batch check on your account. Entries are deleted automatically after the retention period (30 days by default)."
      />

      <form onSubmit={onFilter} className="card flex flex-col gap-3 p-4 sm:flex-row sm:items-end">
        <div className="flex-1">
          <label className="text-xs font-semibold uppercase tracking-wide text-ink-mute">
            Search
          </label>
          <input
            className="input mt-1"
            placeholder="Filter by email..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <div className="sm:w-44">
          <label className="text-xs font-semibold uppercase tracking-wide text-ink-mute">
            Status
          </label>
          <select
            className="input mt-1"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
          >
            <option value="">All</option>
            <option value="valid">Valid</option>
            <option value="invalid">Invalid</option>
            <option value="risky">Risky</option>
            <option value="unknown">Unknown</option>
          </select>
        </div>
        <button type="submit" className="btn-primary">
          Apply
        </button>
      </form>

      <div className="card overflow-hidden">
        {loading ? (
          <div className="p-6">
            <LoadingSpinner label="Loading history..." />
          </div>
        ) : error ? (
          <p className="p-6 text-sm text-bad">{error}</p>
        ) : items.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No matching records"
              description="Try clearing filters or verify an email first."
            />
          </div>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-sm">
                <thead className="bg-surface-soft text-xs uppercase tracking-wide text-ink-mute">
                  <tr>
                    <th className="px-5 py-3 font-semibold">Email</th>
                    <th className="px-5 py-3 font-semibold">Status</th>
                    <th className="px-5 py-3 font-semibold">Score</th>
                    <th className="px-5 py-3 font-semibold">SMTP</th>
                    <th className="px-5 py-3 font-semibold">Timestamp</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((row) => (
                    <tr key={row.id} className="border-t border-line">
                      <td className="px-5 py-3">
                        <p className="font-medium text-ink">{row.email}</p>
                        {row.reason ? (
                          <p className="mt-0.5 max-w-md truncate text-xs text-ink-mute">
                            {row.reason}
                          </p>
                        ) : null}
                      </td>
                      <td className="px-5 py-3">
                        <StatusBadge status={row.status} />
                      </td>
                      <td className="px-5 py-3 text-ink">{row.score}</td>
                      <td className="px-5 py-3 capitalize text-ink-soft">
                        {row.smtp_status}
                      </td>
                      <td className="px-5 py-3 text-ink-mute">
                        {new Date(row.created_at).toLocaleString()}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="flex items-center justify-between border-t border-line px-5 py-3 text-sm text-ink-soft">
              <span>
                Page {page} of {totalPages} · {total} total
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={page <= 1}
                  onClick={() => void load(page - 1, search, status)}
                >
                  Previous
                </button>
                <button
                  type="button"
                  className="btn-secondary"
                  disabled={page >= totalPages}
                  onClick={() => void load(page + 1, search, status)}
                >
                  Next
                </button>
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
