import { useEffect, useState } from "react";
import { downloadAdminUpload, fetchAdminUploads, type AdminUpload } from "../../api/auth";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { StatusBadge } from "../../components/StatusBadge";

const PAGE_SIZE = 20;

export function AdminUploadsPage() {
  const [items, setItems] = useState<AdminUpload[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    fetchAdminUploads(page)
      .then((data) => {
        if (!active) return;
        setItems(data.items);
        setTotal(data.total);
      })
      .catch((err) => active && setError(err instanceof Error ? err.message : "Failed to load uploads"))
      .finally(() => active && setLoading(false));
    return () => {
      active = false;
    };
  }, [page]);

  function download(upload: AdminUpload, file: "original" | "results") {
    setError(null);
    downloadAdminUpload(upload, file).catch((err) =>
      setError(err instanceof Error ? err.message : "Download failed")
    );
  }

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6">
      <header className="border-b border-line pb-5">
        <p className="text-[11px] font-bold uppercase tracking-[0.22em] text-[var(--accent-dark)]">
          Admin
        </p>
        <h1 className="page-title">Customer uploads</h1>
        <p className="page-subtitle">
          Lists customers uploaded in the last 7 days. Customers can open them for 2 days; after 7
          days they are deleted for everyone.
        </p>
      </header>

      {error ? <p className="alert alert-error">{error}</p> : null}

      <section className="card">
        {loading ? (
          <div className="p-8">
            <LoadingSpinner label="Loading uploads…" />
          </div>
        ) : items.length === 0 ? (
          <p className="p-6 text-sm text-[var(--ink-mute)]">No uploads in the last 7 days.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[860px] text-left text-sm">
              <thead className="border-b border-[var(--line)] text-xs uppercase tracking-wide text-[var(--ink-mute)]">
                <tr>
                  <th className="px-5 py-3 font-semibold">Customer</th>
                  <th className="px-4 py-3 font-semibold">List</th>
                  <th className="px-4 py-3 font-semibold">Emails</th>
                  <th className="px-4 py-3 font-semibold">Status</th>
                  <th className="px-4 py-3 font-semibold">Uploaded</th>
                  <th className="px-4 py-3 font-semibold">Deleted on</th>
                  <th className="px-4 py-3 font-semibold">Download</th>
                </tr>
              </thead>
              <tbody>
                {items.map((u) => (
                  <tr key={u.job_id} className="border-b border-[var(--line)] last:border-0">
                    <td className="px-5 py-3 font-medium">{u.user_email}</td>
                    <td className="max-w-[16rem] break-all px-4 py-3">{u.filename}</td>
                    <td className="px-4 py-3">{u.total.toLocaleString()}</td>
                    <td className="px-4 py-3">
                      <StatusBadge status={u.status} />
                    </td>
                    <td className="px-4 py-3 text-[var(--ink-soft)]">
                      {new Date(u.created_at).toLocaleString()}
                    </td>
                    <td className="px-4 py-3 text-[var(--ink-soft)]">
                      {new Date(u.expires_at).toLocaleString()}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <button
                        type="button"
                        className="text-xs font-semibold underline"
                        onClick={() => download(u, "original")}
                      >
                        Uploaded file
                      </button>
                      {u.results_ready ? (
                        <button
                          type="button"
                          className="ml-4 text-xs font-semibold underline"
                          onClick={() => download(u, "results")}
                        >
                          Results
                        </button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {totalPages > 1 ? (
        <div className="flex items-center justify-between text-sm text-[var(--ink-mute)]">
          <button
            type="button"
            className="btn-secondary"
            disabled={page <= 1 || loading}
            onClick={() => setPage(page - 1)}
          >
            Previous
          </button>
          <span>
            Page {page} of {totalPages}
          </span>
          <button
            type="button"
            className="btn-secondary"
            disabled={page >= totalPages || loading}
            onClick={() => setPage(page + 1)}
          >
            Next
          </button>
        </div>
      ) : null}
    </div>
  );
}
