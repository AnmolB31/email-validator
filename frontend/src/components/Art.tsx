// Hand-drawn scenes for the landing page. The paper background was removed, so they sit on
// any surface; in dark mode they are inverted into a chalk look (see .art in index.css).
import bouncer from "../assets/art/bouncer.webp";
import inspect from "../assets/art/inspect.webp";
import machine from "../assets/art/machine.webp";
import scale from "../assets/art/scale.webp";
import shield from "../assets/art/shield.webp";
import workflow from "../assets/art/workflow.webp";

const ART = {
  scale: { src: scale, w: 787, h: 617, alt: "A scale where a bounced email outweighs the small cost of checking" },
  machine: { src: machine, w: 784, h: 690, alt: "A machine sorting a list: good emails out, bad ones in the bin" },
  workflow: {
    src: workflow,
    w: 633,
    h: 979,
    alt: "A list is uploaded, each email is checked on a conveyor belt, and the results come out as valid and risky lists to download",
  },
  shield: { src: shield, w: 863, h: 631, alt: "Someone holding a shield that stops bad emails" },
  inspect: { src: inspect, w: 873, h: 647, alt: "Someone looking closely at emails through a magnifying glass" },
  bouncer: { src: bouncer, w: 853, h: 641, alt: "A doorman turning away a broken email and letting good ones in" },
};

/** One illustration. `inverse` is for dark boxes on a light page (and light boxes on a dark one). */
export function Art({
  name,
  className = "",
  inverse = false,
}: {
  name: keyof typeof ART;
  className?: string;
  inverse?: boolean;
}) {
  const a = ART[name];
  return (
    <img
      src={a.src}
      width={a.w}
      height={a.h}
      alt={a.alt}
      loading="lazy"
      decoding="async"
      draggable={false}
      className={`art block ${inverse ? "art-inverse" : ""} ${className}`}
    />
  );
}
