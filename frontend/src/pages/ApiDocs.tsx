import { getApiBase } from "../api/client";
import { PageHeader } from "../components/PageHeader";

export function ApiDocs() {
  const apiBase = getApiBase();
  const base = apiBase || window.location.origin;
  const swaggerUrl = `${base}/docs`;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="API"
        title="API & developer access"
        description="Use the same validation engine from your own software: single checks, batches of 200 and bulk files, authenticated with an API key."
      />

      <div className="card p-6">
        <p className="text-sm font-semibold text-ink">Interactive Swagger UI</p>
        <p className="mt-1 text-sm text-ink-mute">
          OpenAPI documentation served by FastAPI.
        </p>
        <a
          href={swaggerUrl}
          target="_blank"
          rel="noreferrer"
          className="btn-primary mt-4 inline-flex"
        >
          Open {swaggerUrl}
        </a>
      </div>

      <div className="card overflow-hidden">
        <div className="border-b border-line px-5 py-4">
          <h2 className="font-display text-lg font-semibold">Quick start example</h2>
        </div>
        <pre className="overflow-x-auto bg-code p-5 text-sm leading-relaxed text-code-fg">
{`# 1. Create an API key in Settings, then:
export KEY=vm_live_xxxxxxxx

# Single email
curl -X POST ${base}/api/v1/verify \\
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \\
  -d '{"email":"priya.sharma@company.com"}'

# Batch (up to 200 emails, answer in one call)
curl -X POST ${base}/api/v1/verify/batch \\
  -H "X-API-Key: $KEY" -H "Content-Type: application/json" \\
  -d '{"emails":["a@company.com","b@gmail.com"]}'

# Bulk file (CSV / TXT / XLSX, up to 50,000 rows) + optional webhook
curl -X POST ${base}/api/v1/bulk -H "X-API-Key: $KEY" \\
  -F "file=@contacts.csv" -F "callback_url=https://your-app.com/hooks/valimail"

# Progress, then results
curl ${base}/api/v1/bulk/{job_id} -H "X-API-Key: $KEY"
curl -OJ "${base}/api/v1/bulk/{job_id}/download?status=valid" -H "X-API-Key: $KEY"
curl -OJ "${base}/api/v1/bulk/{job_id}/download?format=xlsx" -H "X-API-Key: $KEY"`}
        </pre>
      </div>

      <div className="card p-5 text-sm text-ink-soft">
        <p className="font-semibold text-ink">Endpoints</p>
        <ul className="mt-3 space-y-2">
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">GET /health</code> — service health
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">POST /api/v1/verify</code> — single email
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">POST /api/v1/verify/batch</code> — up to 200 emails in one call
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">POST /api/v1/bulk</code> — upload a list (CSV/TXT/XLSX), optional callback_url
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">GET /api/v1/bulk</code> — your recent jobs
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">GET /api/v1/bulk/&#123;id&#125;</code> — progress, counts, ETA
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">POST /api/v1/bulk/&#123;id&#125;/cancel</code> — cancel (unprocessed rows refunded)
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">GET /api/v1/bulk/&#123;id&#125;/download</code> — ?format=csv|xlsx|zip &status=valid|risky|invalid|unknown
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">GET /api/v1/bulk/&#123;id&#125;/preview</code> — rows as JSON
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">DELETE /api/v1/bulk/&#123;id&#125;</code> — delete job and files
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">GET/POST/DELETE /api/v1/account/rules</code> — allow / block list
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">GET/POST/DELETE /api/v1/account/delivery-results</code> — bounces and deliveries from your campaigns
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">GET /api/v1/history</code> — paginated history
          </li>
          <li>
            <code className="rounded bg-surface-soft px-1.5 py-0.5">GET /api/v1/stats</code> — dashboard metrics
          </li>
        </ul>
        <p className="mt-4">
          Webhooks: when a bulk job finishes we POST a JSON summary to your <code className="rounded bg-surface-soft px-1.5 py-0.5">callback_url</code>, signed with
          an <code className="rounded bg-surface-soft px-1.5 py-0.5">X-ValiMail-Signature: sha256=…</code> HMAC header.
        </p>
      </div>
    </div>
  );
}
