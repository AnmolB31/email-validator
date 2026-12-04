import { FormEvent, useState } from "react";
import { KpiGrid, KpiTile, type KpiTone } from "../../components/KpiTile";
import { ServiceShell } from "../../components/ServiceShell";

type Result = {
  provider: string;
  folder: "Inbox" | "Promotions" | "Spam" | "Missing";
  pct: number;
};

function simulatePlacement(subject: string, fromDomain: string): Result[] {
  const seed = (subject + fromDomain).length;
  const authBoost = fromDomain.includes(".") ? 8 : 0;
  const promoBias = /sale|offer|deal|free|%|urgent/i.test(subject) ? 18 : 0;
  const inbox = Math.max(12, Math.min(92, 70 + authBoost - promoBias + (seed % 7)));
  const promo = Math.max(4, Math.min(55, 12 + promoBias));
  const spam = Math.max(2, Math.min(35, 100 - inbox - promo - 5));
  const missing = Math.max(1, 100 - inbox - promo - spam);
  return [
    { provider: "Gmail", folder: inbox >= 55 ? "Inbox" : promoBias > 10 ? "Promotions" : "Spam", pct: inbox },
    { provider: "Outlook", folder: inbox >= 50 ? "Inbox" : "Spam", pct: Math.max(10, inbox - 6) },
    { provider: "Yahoo", folder: spam > 20 ? "Spam" : "Inbox", pct: Math.max(8, inbox - 10) },
    { provider: "Apple Mail", folder: "Inbox", pct: Math.max(15, inbox - 3) },
    { provider: "Other", folder: missing > 8 ? "Missing" : "Inbox", pct: missing },
  ];
}

const FOLDER_TONE: Record<Result["folder"], KpiTone> = {
  Inbox: "good",
  Promotions: "warn",
  Spam: "bad",
  Missing: "neutral",
};

export function InboxPlacement() {
  const [subject, setSubject] = useState("Your weekly product update");
  const [fromDomain, setFromDomain] = useState("news.acme.com");
  const [results, setResults] = useState<Result[] | null>(null);

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    setResults(simulatePlacement(subject, fromDomain));
  }

  return (
    <ServiceShell
      title="Inbox Placement Test"
      preview
      subtitle="Estimate where a campaign is likely to land (inbox, promotions, spam) from its subject line and sending domain. Estimates only — no seed inboxes are used."
    >
      <form onSubmit={onSubmit} className="card space-y-4 p-5 sm:p-6">
        <div>
          <label className="text-sm font-semibold text-ink">Subject line</label>
          <input className="input mt-1" value={subject} onChange={(e) => setSubject(e.target.value)} />
        </div>
        <div>
          <label className="text-sm font-semibold text-ink">From domain</label>
          <input className="input mt-1" value={fromDomain} onChange={(e) => setFromDomain(e.target.value)} />
        </div>
        <button className="btn-primary" type="submit">Run placement test</button>
      </form>

      {results ? (
        <KpiGrid cols={3}>
          {results.map((r) => (
            <KpiTile
              key={r.provider}
              label={r.provider}
              value={`${r.pct}%`}
              hint={r.folder}
              tone={FOLDER_TONE[r.folder]}
            />
          ))}
        </KpiGrid>
      ) : null}
    </ServiceShell>
  );
}
