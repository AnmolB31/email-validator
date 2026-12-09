// Hand-drawn people from Open Doodles by Pablo Stanley (opendoodles.com), CC0 public domain.
// The SVGs were cleaned up and their two colours swapped for classes, so they follow the
// theme: lines in the text colour, the highlight in the accent colour (see .doodle in index.css).
import meditating from "../assets/doodles/meditating.svg?raw";
import sittingReading from "../assets/doodles/sitting-reading.svg?raw";
import strolling from "../assets/doodles/strolling.svg?raw";

const DOODLES = { meditating, "sitting-reading": sittingReading, strolling };

/** A faded, gently floating illustration. Decorative only: hidden from screen readers. */
export function Doodle({
  name,
  className = "",
  inverse = false,
}: {
  name: keyof typeof DOODLES;
  className?: string;
  /** For dark boxes on a light page (and the other way round) */
  inverse?: boolean;
}) {
  return (
    <div
      aria-hidden
      className={`doodle ${inverse ? "doodle-inverse" : ""} ${className}`}
      // Our own static files, bundled at build time
      dangerouslySetInnerHTML={{ __html: DOODLES[name] }}
    />
  );
}
