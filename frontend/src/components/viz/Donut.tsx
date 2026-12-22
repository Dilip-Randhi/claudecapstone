import { useState } from "react";

export interface DonutSegment {
  key: string;
  label: string;
  /** Size of the segment (a count); only its proportion is drawn. */
  value: number;
  /** Display text for the value, e.g. "59 store-days". */
  text: string;
  /** Share label computed by the API, e.g. "89.4%". */
  share: string | null;
  color: string;
}

/** Part-to-whole ring for at most six segments: hover or focus a segment to read it; the centre shows the headline. */
export function Donut({
  segments,
  centerValue,
  centerLabel,
  ariaLabel,
  size = 156,
  onSelect,
}: {
  segments: DonutSegment[];
  centerValue: string;
  centerLabel: string;
  ariaLabel: string;
  size?: number;
  onSelect?: (key: string) => void;
}) {
  const [hover, setHover] = useState<string | null>(null);
  const total = segments.reduce((a, s) => a + s.value, 0);
  const r = size / 2 - 10;
  const c = size / 2;
  const gap = segments.filter((s) => s.value > 0).length > 1 ? 0.012 : 0;
  const arcs = segments.map((s, idx) => {
    const f = total > 0 ? s.value / total : 0;
    const before = segments.slice(0, idx).reduce((t, x) => t + x.value, 0);
    const start = total > 0 ? before / total : 0;
    const a0 = start * Math.PI * 2 - Math.PI / 2 + gap * Math.PI;
    const a1 = (start + f) * Math.PI * 2 - Math.PI / 2 - gap * Math.PI;
    const large = a1 - a0 > Math.PI ? 1 : 0;
    const full = f >= 0.9999;
    const d = full
      ? `M${c} ${c - r}A${r} ${r} 0 1 1 ${c - 0.01} ${c - r}`
      : f <= 0
        ? ""
        : `M${(c + r * Math.cos(a0)).toFixed(2)} ${(c + r * Math.sin(a0)).toFixed(2)}A${r} ${r} 0 ${large} 1 ${(c + r * Math.cos(a1)).toFixed(2)} ${(c + r * Math.sin(a1)).toFixed(2)}`;
    return { s, d };
  });
  const focus = segments.find((s) => s.key === hover);
  return (
    <div className="viz-donut" style={{ width: size, height: size }}>
      <svg width={size} height={size} role="img" aria-label={ariaLabel} onPointerLeave={() => setHover(null)}>
        <circle cx={c} cy={c} r={r} className="viz-donut-track" />
        {arcs.map(({ s, d }, i) =>
          d ? (
            <path
              key={s.key}
              d={d}
              className={`viz-donut-arc${hover === s.key ? " is-hover" : hover ? " is-dim" : ""}`}
              style={{ stroke: s.color, ["--i" as string]: i }}
              tabIndex={0}
              role="button"
              aria-label={`${s.label}: ${s.text}${s.share ? `, ${s.share}` : ""}`}
              onPointerEnter={() => setHover(s.key)}
              onFocus={() => setHover(s.key)}
              onBlur={() => setHover(null)}
              onClick={() => onSelect?.(s.key)}
              onKeyDown={(e) => (e.key === "Enter" ? onSelect?.(s.key) : undefined)}
            />
          ) : null,
        )}
      </svg>
      <div className="viz-donut-center" aria-hidden="true">
        <strong>{focus ? (focus.share ?? focus.text) : centerValue}</strong>
        <span>{focus ? focus.label : centerLabel}</span>
      </div>
    </div>
  );
}
