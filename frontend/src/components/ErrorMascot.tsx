export type MascotMood = "lost" | "broken" | "asleep" | "updated";

const INK = "var(--ink)";
const ACCENT = "var(--accent)";
const SPARKLE = "M0 -7 L2 -2 L7 0 L2 2 L0 7 L-2 2 L-7 0 L-2 -2 Z";

/** A small envelope (mail in transit) drifting behind the mascot. */
function Letter({ y, delay }: { y: number; delay: string }) {
  return (
    <g className="mascot-drift" style={{ animationDelay: delay }}>
      <rect x="0" y={y} width="18" height="12" rx="2.5" fill="var(--bg-elevated)" stroke={ACCENT} strokeWidth="1.5" />
      <path d={`M1.5 ${y + 2} L9 ${y + 7} L16.5 ${y + 2}`} fill="none" stroke={ACCENT} strokeWidth="1.5" />
    </g>
  );
}

/** Rising symbols: "?" when lost, "Z" when asleep. */
function Rising({ chars, x, y }: { chars: [string, number][]; x: number; y: number }) {
  return (
    <>
      {chars.map(([char, size], i) => (
        <text
          key={i}
          x={x + i * 6}
          y={y - i * 4}
          fontSize={size}
          fontWeight="800"
          fill={char === "?" ? ACCENT : "var(--ink-mute)"}
          className="mascot-rise"
          style={{ animationDelay: `${i * 1.1}s` }}
        >
          {char}
        </text>
      ))}
    </>
  );
}

function Eyes({ mood }: { mood: MascotMood }) {
  const stroke = { fill: "none", stroke: INK, strokeWidth: 3.5, strokeLinecap: "round" as const };
  if (mood === "lost") {
    return (
      <g className="mascot-blink">
        <g className="mascot-look">
          {[94, 126].map((cx) => (
            <g key={cx}>
              <circle cx={cx} cy="113" r="5.5" fill={INK} />
              <circle cx={cx + 1.8} cy="111.2" r="1.7" fill="var(--bg-elevated)" />
            </g>
          ))}
        </g>
      </g>
    );
  }
  if (mood === "broken") {
    return <path d="M89 108 L99 118 M99 108 L89 118 M121 108 L131 118 M131 108 L121 118" {...stroke} />;
  }
  // Happy arcs when updated, closed eyes when asleep
  const d = mood === "updated" ? "M88 116 Q94 107 100 116 M120 116 Q126 107 132 116" : "M88 112 Q94 119 100 112 M120 112 Q126 119 132 112";
  return <path d={d} {...stroke} />;
}

function Mouth({ mood }: { mood: MascotMood }) {
  if (mood === "lost") return <ellipse cx="110" cy="129" rx="3.5" ry="4.5" fill={INK} />;
  const d = {
    broken: "M99 130 Q104.5 125 110 130 T121 130",
    asleep: "M105 129 Q110 132 115 129",
    updated: "M100 125 Q110 136 120 125",
  }[mood];
  return <path d={d} fill="none" stroke={INK} strokeWidth="3" strokeLinecap="round" />;
}

/** A cartoon envelope whose mood matches the error: lost, broken, asleep or freshly updated. */
export function ErrorMascot({ mood }: { mood: MascotMood }) {
  return (
    <svg viewBox="0 0 220 190" className="mascot mx-auto h-44 w-auto" aria-hidden="true">
      <Letter y={26} delay="0s" />
      <Letter y={156} delay="3.5s" />

      {mood === "updated" ? (
        <circle
          cx="110"
          cy="100"
          r="72"
          fill="none"
          stroke="var(--accent-soft)"
          strokeWidth="6"
          strokeDasharray="60 22"
          strokeLinecap="round"
          className="mascot-spin"
        />
      ) : null}

      <ellipse cx="110" cy="176" rx="46" ry="6" fill={INK} className="mascot-shadow" />

      <g className="mascot-float">
        <g className={mood === "broken" ? "mascot-wobble" : mood === "asleep" ? "mascot-breathe" : undefined}>
          <rect x="50" y="60" width="120" height="82" rx="14" fill="var(--bg-elevated)" stroke={ACCENT} strokeWidth="4" />
          <path d="M56 68 L110 100 L164 68" fill="none" stroke={ACCENT} strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" />
          <circle cx="78" cy="125" r="6" fill="var(--accent-soft)" />
          <circle cx="142" cy="125" r="6" fill="var(--accent-soft)" />
          <Eyes mood={mood} />
          <Mouth mood={mood} />
          {mood === "broken" ? (
            <rect x="148" y="54" width="30" height="10" rx="3" transform="rotate(35 163 59)" fill="var(--accent-soft)" stroke={ACCENT} strokeWidth="2" />
          ) : null}
        </g>

        {mood === "lost" ? <Rising chars={[["?", 24], ["?", 17]]} x={172} y={64} /> : null}
        {mood === "asleep" ? <Rising chars={[["Z", 14], ["Z", 18], ["Z", 23]]} x={166} y={62} /> : null}
        {mood === "broken" ? (
          <g transform="translate(110 34)">
            <g className="mascot-orbit">
              {[0, 120, 240].map((angle) => (
                <path key={angle} d={SPARKLE} fill={ACCENT} transform={`rotate(${angle}) translate(22 0) scale(0.8)`} />
              ))}
            </g>
          </g>
        ) : null}
      </g>

      {mood === "updated"
        ? [
            [36, 58, "0s"],
            [184, 50, "0.6s"],
            [178, 146, "1.2s"],
            [42, 140, "1.8s"],
          ].map(([x, y, delay]) => (
            <g key={`${x}-${y}`} transform={`translate(${x} ${y})`}>
              <path d={SPARKLE} fill={ACCENT} className="mascot-twinkle" style={{ animationDelay: delay as string }} />
            </g>
          ))
        : null}
    </svg>
  );
}
