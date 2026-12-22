import { useMemo, useState, type KeyboardEvent } from "react";
import { ChartTooltip } from "./ChartTooltip";
import { niceTicks, shortDate, useWidth } from "./useChartBox";
import type { TrendSeries } from "./AreaTrend";

/**
 * Stacked columns over time (parts of one whole). Thin bars (max 24px), 2px surface gaps between segments,
 * rounded data end, hover lifts the whole column and lists every segment.
 */
export function StackedBars({
  buckets,
  series,
  totals,
  yFormat,
  ariaLabel,
  height = 240,
  formatBucket = shortDate,
  onPick,
}: {
  buckets: string[];
  series: TrendSeries[];
  /** Display text of each column's total (from the API). */
  totals?: (string | null)[];
  yFormat: (n: number) => string;
  ariaLabel: string;
  height?: number;
  formatBucket?: (b: string) => string;
  onPick?: (index: number) => void;
}) {
  const [ref, width] = useWidth<HTMLDivElement>(640);
  const [hover, setHover] = useState<number | null>(null);
  const m = { l: 58, r: 12, t: 14, b: 26 };
  const pw = Math.max(40, width - m.l - m.r);
  const ph = height - m.t - m.b;
  const n = buckets.length;
  const sums = useMemo(() => buckets.map((_, i) => series.reduce((a, s) => a + (s.values[i] ?? 0), 0)), [buckets, series]);
  const ticks = niceTicks(Math.max(0, ...sums));
  const top = ticks[ticks.length - 1] ?? 1;
  const band = pw / Math.max(1, n);
  const bw = Math.min(24, Math.max(4, band * 0.6));
  const y = (v: number) => m.t + ph - (v / top) * ph;
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(pw / 72))));
  const key = (e: KeyboardEvent) => {
    if (e.key === "ArrowRight") setHover((h) => Math.min(n - 1, (h ?? -1) + 1));
    else if (e.key === "ArrowLeft") setHover((h) => Math.max(0, (h ?? n) - 1));
    else if (e.key === "Enter" && hover !== null) onPick?.(hover);
    else if (e.key === "Escape") setHover(null);
  };
  if (n === 0) return null;
  return (
    <div className="viz-chart" ref={ref} style={{ height }}>
      <div className="viz-chart-focus" tabIndex={0} role="group" aria-label={`${ariaLabel}. Use left and right arrow keys to read values.`} onKeyDown={key} onBlur={() => setHover(null)}>
        <svg width={width} height={height} className="viz-svg" onPointerLeave={() => setHover(null)}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={m.l} x2={m.l + pw} y1={y(t)} y2={y(t)} className={t === 0 ? "viz-axis" : "viz-grid"} />
              <text x={m.l - 8} y={y(t)} className="viz-tick" textAnchor="end" dominantBaseline="middle">
                {yFormat(t)}
              </text>
            </g>
          ))}
          {buckets.map((b, i) => {
            const cx = m.l + band * i + band / 2;
            let acc = 0;
            const segs = series.map((s) => {
              const v = s.values[i] ?? 0;
              const y0 = y(acc);
              acc += v;
              return { s, v, y0, y1: y(acc) };
            });
            const topIdx = segs.reduce((t, g, k) => (g.v > 0 ? k : t), -1);
            return (
              <g key={b} className={`viz-col${hover === i ? " is-hover" : ""}`} style={{ ["--i" as string]: i }} onPointerMove={() => setHover(i)} onClick={() => onPick?.(i)}>
                <rect x={m.l + band * i} y={m.t} width={band} height={ph} fill="transparent" />
                {segs.map((g, k) => {
                  const h = g.y0 - g.y1 - (k === topIdx || g.v === 0 ? 0 : 2);
                  if (g.v <= 0 || h <= 0) return null;
                  const r = k === topIdx ? Math.min(4, h) : 0;
                  const x0 = cx - bw / 2;
                  const yt = g.y1;
                  const d = r
                    ? `M${x0} ${yt + h}V${yt + r}Q${x0} ${yt} ${x0 + r} ${yt}H${x0 + bw - r}Q${x0 + bw} ${yt} ${x0 + bw} ${yt + r}V${yt + h}Z`
                    : `M${x0} ${yt}H${x0 + bw}V${yt + h}H${x0}Z`;
                  return <path key={g.s.key} d={d} style={{ fill: g.s.color }} className="viz-seg" />;
                })}
                {i % every === 0 ? (
                  <text x={cx} y={height - 6} className="viz-tick" textAnchor="middle">
                    {formatBucket(b)}
                  </text>
                ) : null}
              </g>
            );
          })}
        </svg>
      </div>
      {hover !== null ? (
        <ChartTooltip
          x={m.l + band * hover + band / 2 + (m.l + band * hover > width * 0.6 ? -bw : bw)}
          y={m.t}
          containerWidth={width}
          title={formatBucket(buckets[hover] ?? "")}
          rows={[...series.map((s) => ({ label: s.label, value: s.texts[hover] ?? "-", color: s.color })), ...(totals?.[hover] ? [{ label: "Total", value: totals[hover] as string }] : [])]}
        />
      ) : null}
    </div>
  );
}
