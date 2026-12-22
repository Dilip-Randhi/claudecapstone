import { useMemo, useState, type KeyboardEvent } from "react";
import { ChartTooltip } from "./ChartTooltip";
import { niceTicks, shortDate, useWidth } from "./useChartBox";

export interface TrendSeries {
  key: string;
  label: string;
  color: string;
  /** Raw values on the single y axis (paise or counts); null = no data in that bucket. */
  values: (number | null)[];
  /** Display text per bucket (formatted by the API); shown in the tooltip. */
  texts: (string | null)[];
}

/**
 * Line / soft-area trend on one y axis with a snapping hover crosshair, one tooltip listing every series,
 * an accented end point with a direct value label, keyboard stepping (arrow keys) and click-to-pick.
 */
export function AreaTrend({
  buckets,
  series,
  yFormat,
  ariaLabel,
  height = 260,
  area = true,
  onPick,
  selected,
  formatBucket = shortDate,
}: {
  buckets: string[];
  series: TrendSeries[];
  yFormat: (n: number) => string;
  ariaLabel: string;
  height?: number;
  area?: boolean;
  onPick?: (index: number) => void;
  selected?: number | null;
  formatBucket?: (b: string) => string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>(640);
  const [hover, setHover] = useState<number | null>(null);
  const m = { l: 58, r: 20, t: 22, b: 26 };
  const pw = Math.max(40, width - m.l - m.r);
  const ph = height - m.t - m.b;
  const max = useMemo(() => Math.max(0, ...series.flatMap((s) => s.values.filter((v): v is number => v !== null))), [series]);
  const ticks = niceTicks(max);
  const top = ticks[ticks.length - 1] ?? 1;
  const n = buckets.length;
  const x = (i: number) => m.l + (n <= 1 ? pw / 2 : (i * pw) / (n - 1));
  const y = (v: number) => m.t + ph - (v / top) * ph;
  const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(pw / 72))));
  const active = hover;

  const move = (clientX: number, el: Element) => {
    const r = el.getBoundingClientRect();
    const rel = (clientX - r.left - m.l) / pw;
    setHover(Math.max(0, Math.min(n - 1, Math.round(rel * (n - 1)))));
  };
  const key = (e: KeyboardEvent) => {
    if (e.key === "ArrowRight") setHover((h) => Math.min(n - 1, (h ?? -1) + 1));
    else if (e.key === "ArrowLeft") setHover((h) => Math.max(0, (h ?? n) - 1));
    else if (e.key === "Home") setHover(0);
    else if (e.key === "End") setHover(n - 1);
    else if ((e.key === "Enter" || e.key === " ") && active !== null && onPick) {
      e.preventDefault();
      onPick(active);
    } else if (e.key === "Escape") setHover(null);
  };

  if (n === 0) return null;
  return (
    <div className="viz-chart" ref={ref} style={{ height }}>
      <div
        className="viz-chart-focus"
        tabIndex={0}
        role="group"
        aria-label={`${ariaLabel}. Use left and right arrow keys to read values${onPick ? ", Enter to open" : ""}.`}
        onKeyDown={key}
        onBlur={() => setHover(null)}
      >
        <svg width={width} height={height} className="viz-svg" onPointerMove={(e) => move(e.clientX, e.currentTarget)} onPointerLeave={() => setHover(null)} onClick={() => active !== null && onPick?.(active)} style={{ cursor: onPick ? "pointer" : "default" }}>
          {ticks.map((t) => (
            <g key={t}>
              <line x1={m.l} x2={m.l + pw} y1={y(t)} y2={y(t)} className={t === 0 ? "viz-axis" : "viz-grid"} />
              <text x={m.l - 8} y={y(t)} className="viz-tick" textAnchor="end" dominantBaseline="middle">
                {yFormat(t)}
              </text>
            </g>
          ))}
          {buckets.map((b, i) =>
            i % every === 0 ? (
              <text key={b} x={x(i)} y={height - 6} className="viz-tick" textAnchor="middle">
                {formatBucket(b)}
              </text>
            ) : null,
          )}
          <g className="viz-reveal">
            {series.map((s) => {
              const pts = s.values.map((v, i) => (v === null ? null : ([x(i), y(v)] as const)));
              const d = pts.reduce<string>((acc, p) => (p ? `${acc}${acc ? "L" : "M"}${p[0].toFixed(1)} ${p[1].toFixed(1)}` : acc), "");
              const firstIdx = pts.findIndex((p) => p !== null);
              const lastIdx = pts.length - 1 - [...pts].reverse().findIndex((p) => p !== null);
              const first = pts[firstIdx];
              const last = pts[lastIdx];
              if (!d || !first || !last) return null;
              return (
                <g key={s.key}>
                  {area ? <path d={`${d}L${last[0].toFixed(1)} ${y(0)}L${first[0].toFixed(1)} ${y(0)}Z`} className="viz-area" style={{ fill: s.color }} /> : null}
                  <path d={d} className="viz-line" style={{ stroke: s.color }} />
                  <circle cx={last[0]} cy={last[1]} r={4} className="viz-dot" style={{ fill: s.color }} />
                  {series.length === 1 ? (
                    <text x={last[0]} y={last[1] - 12} className="viz-endlabel" textAnchor="end">
                      {yFormat(s.values[lastIdx] ?? 0)}
                    </text>
                  ) : null}
                </g>
              );
            })}
          </g>
          {selected !== null && selected !== undefined && selected < n ? <line x1={x(selected)} x2={x(selected)} y1={m.t} y2={m.t + ph} className="viz-select" /> : null}
          {active !== null ? (
            <g pointerEvents="none">
              <line x1={x(active)} x2={x(active)} y1={m.t} y2={m.t + ph} className="viz-cross" />
              {series.map((s) => {
                const v = s.values[active];
                return v === null || v === undefined ? null : <circle key={s.key} cx={x(active)} cy={y(v)} r={4} className="viz-dot" style={{ fill: s.color }} />;
              })}
            </g>
          ) : null}
        </svg>
      </div>
      {active !== null ? (
        <ChartTooltip
          x={x(active) + (x(active) > width * 0.6 ? -12 : 12)}
          y={m.t}
          containerWidth={width}
          title={formatBucket(buckets[active] ?? "")}
          rows={series.map((s) => ({ label: s.label, value: s.texts[active] ?? "No data", color: s.color }))}
          footer={onPick ? "Click to drill down" : undefined}
        />
      ) : null}
    </div>
  );
}
