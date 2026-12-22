import { useState } from "react";
import type { SparkPoint } from "../../types/finance";
import { shortDate, useWidth } from "./useChartBox";

/**
 * Tiny trend line under a KPI: de-emphasised line, current (last) point accented, hover shows bucket and value.
 * Single series, no axes (the card's figure is the label).
 */
export function Sparkline({ points, label, height = 36, color = "var(--series-1)" }: { points: SparkPoint[]; label: string; height?: number; color?: string }) {
  const [ref, width] = useWidth<HTMLDivElement>(160);
  const [hover, setHover] = useState<number | null>(null);
  const vals = points.map((p) => p.value);
  const nums = vals.filter((v): v is number => v !== null);
  if (nums.length < 2) return <div ref={ref} className="viz-spark is-empty" aria-hidden="true" />;
  const pad = 4;
  const lo = Math.min(...nums);
  const hi = Math.max(...nums);
  const span = hi - lo || 1;
  const x = (i: number) => pad + (i * (width - pad * 2)) / (points.length - 1);
  const y = (v: number) => height - pad - ((v - lo) / span) * (height - pad * 2);
  const coords = vals.map((v, i) => (v === null ? null : ([x(i), y(v)] as const)));
  const path = coords.reduce<string>((acc, c) => (c ? `${acc}${acc ? "L" : "M"}${c[0].toFixed(1)} ${c[1].toFixed(1)}` : acc), "");
  const lastIdx = vals.length - 1 - [...vals].reverse().findIndex((v) => v !== null);
  const last = coords[lastIdx];
  const active = hover ?? lastIdx;
  const ac = coords[active];
  const ap = points[active];
  return (
    <div
      ref={ref}
      className="viz-spark"
      role="img"
      aria-label={`${label}: ${points.length} points, latest ${points[lastIdx]?.text ?? ""}`}
      onPointerMove={(e) => {
        const r = e.currentTarget.getBoundingClientRect();
        const i = Math.round(((e.clientX - r.left - pad) / (width - pad * 2)) * (points.length - 1));
        setHover(Math.max(0, Math.min(points.length - 1, i)));
      }}
      onPointerLeave={() => setHover(null)}
    >
      <svg width={width} height={height} aria-hidden="true" focusable="false">
        <path d={`${path}L${x(lastIdx).toFixed(1)} ${height}L${pad} ${height}Z`} className="viz-spark-area" style={{ fill: color }} />
        <path d={path} className="viz-spark-line" style={{ stroke: color }} />
        {ac ? <circle cx={ac[0]} cy={ac[1]} r={4} className="viz-dot" style={{ fill: color }} /> : null}
        {!ac && last ? <circle cx={last[0]} cy={last[1]} r={4} className="viz-dot" style={{ fill: color }} /> : null}
      </svg>
      {hover !== null && ap ? (
        <span className="viz-spark-tip">
          <strong>{ap.text ?? "-"}</strong> {shortDate(ap.bucket)}
        </span>
      ) : null}
    </div>
  );
}
