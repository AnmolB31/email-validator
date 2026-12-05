import { FormEvent, type ReactNode, useState } from "react";
import { ServerTestResponse, runServerTest } from "../../api/services";
import { CheckStatePill } from "../../components/CheckStatePill";
import { KpiTile } from "../../components/KpiTile";
import { LoadingSpinner } from "../../components/LoadingSpinner";
import { ServiceShell } from "../../components/ServiceShell";
import { useCredits } from "../../credits/CreditsContext";

export function ServerTesting() {
  const { refresh } = useCredits();
  const [domain, setDomain] = useState("");
  const [selector, setSelector] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ServerTestResponse | null>(null);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (!domain.trim() || loading) return;
    setLoading(true);
    setError(null);
    try {
      setResult(await runServerTest(domain.trim(), selector));
    } catch (err) {
      setResult(null);
      setError(err instanceof Error ? err.message : "Server test failed");
    } finally {
      setLoading(false);
      void refresh();
    }
  }

  const dkimNote =
    result?.dkim.state === "not_found" && result.dkim.checked_selectors?.length
      ? `Checked ${result.dkim.checked_selectors.length} common selectors. Enter your provider's selector above for a definitive answer.`
      : null;

  return (
    <ServiceShell
      title="Email Server Testing"
      subtitle="Live DNS checks for MX, SPF, DKIM and DMARC, validated against the RFCs."
    >
      <form onSubmit={onSubmit} className="card p-5 sm:p-6">
        <div className="grid gap-3 sm:grid-cols-[1fr_14rem_auto] sm:items-end">
          <label className="block">
            <span className="text-sm font-semibold text-ink">Sending domain</span>
            <input
              className="input mt-2"
              value={domain}
              onChange={(e) => setDomain(e.target.value)}
              placeholder="example.com"
              autoComplete="off"
            />
          </label>
          <label className="block">
            <span className="text-sm font-semibold text-ink">
              DKIM selector <span className="font-normal text-ink-mute">(optional)</span>
            </span>
            <input
              className="input mt-2"
              value={selector}
              onChange={(e) => setSelector(e.target.value)}
              placeholder="e.g. google, selector1"
              autoComplete="off"
            />
          </label>
          <button className="btn-primary sm:min-w-[150px]" disabled={loading || !domain.trim()}>
            {loading ? "Testing..." : "Run server test"}
          </button>
        </div>
        {loading ? <div className="mt-4"><LoadingSpinner label="Querying DNS records..." /></div> : null}
        {error ? <p className="mt-4 rounded-lg bg-bad-soft px-4 py-3 text-sm text-bad">{error}</p> : null}
      </form>

      {result ? (
        <div className="space-y-4">
          {result.complete === false ? (
            <div className="card border-warn bg-warn-soft p-4 text-sm text-warn">
              Some lookups failed ({(result.incomplete_checks || []).join(", ")}), so this grade is
              provisional. Run the test again in a minute.
            </div>
          ) : null}

          <div className="card flex flex-wrap items-center justify-between gap-4 p-5">
            <div>
              <p className="font-display text-xl font-semibold text-ink">{result.domain}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <CheckStatePill label="MX" state={result.mx.state} ok={result.mx.ok} />
                <CheckStatePill label="SPF" state={result.spf.state} ok={result.spf.ok} />
                <CheckStatePill label="DKIM" state={result.dkim.state} ok={result.dkim.ok} />
                <CheckStatePill label="DMARC" state={result.dmarc.state} ok={result.dmarc.ok} />
              </div>
            </div>
            <KpiTile
              label="Auth grade"
              value={`${result.grade} · ${result.score}`}
              tone="accent"
              className="w-auto min-w-[8.5rem]"
            />
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <Panel title="MX hosts">
              {result.mx.hosts.length ? (
                <ul className="space-y-1 text-sm text-ink-soft">
                  {result.mx.hosts.map((h) => (
                    <li key={h.host}>
                      {h.host} <span className="text-ink-mute">(priority {h.preference})</span>
                      {h.resolves === false ? (
                        <span className="ml-2 text-xs font-semibold text-bad">does not resolve</span>
                      ) : null}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-ink-mute">
                  {result.mx.state === "unknown" ? "Lookup failed" : result.mx.state === "null_mx" ? "Null MX: domain accepts no email" : "None found"}
                </p>
              )}
            </Panel>
            <Panel title="SPF">
              <pre className="whitespace-pre-wrap break-all text-xs text-ink-soft">
                {result.spf.records.join("\n") || (result.spf.state === "unknown" ? "Lookup failed" : "Missing")}
              </pre>
              {typeof result.spf.dns_lookups === "number" ? (
                <p className={`mt-2 text-xs ${result.spf.dns_lookups > 10 ? "text-bad" : "text-ink-mute"}`}>
                  DNS lookups: {result.spf.dns_lookups} / 10
                  {result.spf.all ? ` · ends in ${result.spf.all}` : ""}
                </p>
              ) : null}
            </Panel>
            <Panel title="DKIM">
              {result.dkim.selectors.length ? (
                <ul className="space-y-2 text-sm text-ink-soft">
                  {result.dkim.selectors.map((s) => (
                    <li key={s.selector}>
                      <span className="font-semibold text-ink">{s.selector}</span>
                      {s.revoked ? (
                        <span className="ml-2 text-xs font-semibold text-bad">revoked</span>
                      ) : s.key_bits ? (
                        <span
                          className={`ml-2 text-xs font-semibold ${s.key_bits < 2048 && s.key_type !== "ed25519" ? "text-warn" : "text-ok"}`}
                        >
                          {(s.key_type || "rsa").toUpperCase()} {s.key_bits}-bit
                        </span>
                      ) : null}
                      <span className="mt-1 block break-all text-xs text-ink-mute">{s.record}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-ink-mute">
                  {result.dkim.state === "unknown" ? "Lookup failed" : dkimNote || "No DKIM key found"}
                </p>
              )}
            </Panel>
            <Panel title="DMARC">
              <pre className="whitespace-pre-wrap break-all text-xs text-ink-soft">
                {result.dmarc.records.join("\n") || (result.dmarc.state === "unknown" ? "Lookup failed" : "Missing")}
              </pre>
              {result.dmarc.inherited_from ? (
                <p className="mt-2 text-xs text-ink-mute">Inherited from {result.dmarc.inherited_from}</p>
              ) : null}
            </Panel>
          </div>

          {result.issues.length ? (
            <div className="card border-warn bg-warn-soft p-4 text-sm text-warn">
              <p className="font-semibold">Issues</p>
              <ul className="mt-2 space-y-1">
                {result.issues.map((i) => (
                  <li key={i}>• {i}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </div>
      ) : null}
    </ServiceShell>
  );
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="card p-4">
      <p className="text-sm font-semibold text-ink">{title}</p>
      <div className="mt-2">{children}</div>
    </div>
  );
}
