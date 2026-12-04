export function ScoreMeter({ score }: { score: number }) {
  const value = Math.max(0, Math.min(100, score));
  const color = value >= 80 ? "#059669" : value >= 50 ? "#d97706" : "#e11d48";

  return (
    <div className="flex items-center gap-4">
      <div
        className="relative grid h-16 w-16 place-items-center border border-line"
        style={{
          background: `conic-gradient(${color} ${value * 3.6}deg, #f4f4f5 0deg)`,
        }}
      >
        <div className="grid h-11 w-11 place-items-center bg-surface-elevated text-center">
          <span className="font-display text-lg font-bold tabular-nums text-ink">
            {Math.round(value)}
          </span>
        </div>
      </div>
      <div>
        <p className="text-sm font-semibold text-ink">Confidence score</p>
        <p className="mt-1 text-sm text-ink-mute">Deterministic multi-signal score</p>
      </div>
    </div>
  );
}
