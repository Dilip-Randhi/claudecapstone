import { useRef, useState, type KeyboardEvent } from "react";
import type { StoreDayStatus } from "../../types/api";
import { ChartTooltip } from "./ChartTooltip";
import { shortDate, useWidth } from "./useChartBox";

export interface HeatRowData {
  id: string;
  label: string;
  sub?: string;
  cells: { date: string; status: StoreDayStatus; text?: string | null; flag?: boolean }[];
}

export const STATE_FILL: Record<StoreDayStatus, string> = {
  FINAL: "var(--state-final)",
  PROVISIONAL: "var(--state-provisional)",
  QUARANTINED: "var(--state-quarantined)",
  AWAITING: "var(--state-awaiting)",
};
const STATE_NAME: Record<StoreDayStatus, string> = { FINAL: "Final", PROVISIONAL: "Provisional", QUARANTINED: "Quarantined", AWAITING: "Awaiting" };

function Glyph({ status, x, y, s }: { status: StoreDayStatus; x: number; y: number; s: number }) {
  const c = x + s / 2;
  const d = y + s / 2;
  const k = s * 0.22;
  switch (status) {
    case "FINAL":
      return <path d={`M${c - k * 1.3} ${d}l${k} ${k}l${k * 1.7} ${-k * 1.9}`} className="viz-glyph" />;
    case "PROVISIONAL":
      return <path d={`M${c} ${d - k * 1.5}a${k * 1.5} ${k * 1.5} 0 0 1 0 ${k * 3}z`} className="viz-glyph is-fill" />;
    case "QUARANTINED":
      return <path d={`M${c - k} ${d - k}l${k * 2} ${k * 2}M${c + k} ${d - k}l${-k * 2} ${k * 2}`} className="viz-glyph" />;
    default:
      return <circle cx={c} cy={d} r={k * 0.7} className="viz-glyph is-fill" />;
  }
}

/**
 * Store x day grid of reconciliation state. Every cell carries a colour, a glyph and (on hover, focus or in the
 * legend) the state name, so colour is never the only channel. Arrow keys move between cells; Enter opens one.
 */
export function StateHeatmap({
  dates,
  rows,
  onSelect,
  ariaLabel,
}: {
  dates: string[];
  rows: HeatRowData[];
  onSelect?: (rowId: string, date: string) => void;
  ariaLabel: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>(720);
  const [hover, setHover] = useState<{ r: number; c: number; x: number; y: number } | null>(null);
  const grid = useRef<HTMLDivElement>(null);
  const labelW = 150;
  const cell = Math.max(16, Math.min(44, Math.floor((width - labelW - 8) / Math.max(1, dates.length))));
  const gap = 2;
  const every = Math.max(1, Math.ceil(46 / (cell + gap)));
  const move = (e: KeyboardEvent<HTMLButtonElement>, r: number, c: number) => {
    const d: Record<string, [number, number]> = { ArrowRight: [0, 1], ArrowLeft: [0, -1], ArrowDown: [1, 0], ArrowUp: [-1, 0] };
    const step = d[e.key];
    if (!step) return;
    e.preventDefault();
    grid.current?.querySelector<HTMLElement>(`[data-r="${r + step[0]}"][data-c="${c + step[1]}"]`)?.focus();
  };
  const hr = hover ? rows[hover.r] : undefined;
  const hc = hover && hr ? hr.cells[hover.c] : undefined;
  return (
    <div className="viz-heat" ref={ref}>
      <div role="grid" aria-label={ariaLabel} ref={grid} onPointerLeave={() => setHover(null)}>
        <div className="viz-heat-axis" style={{ paddingLeft: labelW }} aria-hidden="true">
          {dates.map((d, i) => (
            <span key={d} style={{ width: cell + gap }}>
              {i % every === 0 ? shortDate(d) : ""}
            </span>
          ))}
        </div>
        {rows.map((row, r) => (
          <div role="row" className="viz-heat-row" key={row.id} style={{ ["--i" as string]: Math.min(r, 12) }}>
            <span className="viz-heat-label" style={{ width: labelW }} title={`${row.label}${row.sub ? ` · ${row.sub}` : ""}`}>
              <span className="viz-heat-name">{row.label}</span>
              {row.sub ? <span className="viz-heat-sub">{row.sub}</span> : null}
            </span>
            {row.cells.map((c, ci) => (
              <button
                key={c.date}
                role="gridcell"
                type="button"
                data-r={r}
                data-c={ci}
                data-status={c.status}
                tabIndex={r === 0 && ci === 0 ? 0 : -1}
                className={`viz-heat-cell${hover?.r === r && hover.c === ci ? " is-hover" : ""}`}
                style={{ width: cell, height: cell, marginRight: gap, ["--cell" as string]: STATE_FILL[c.status] }}
                aria-label={`${row.label}, ${c.date}: ${STATE_NAME[c.status]}${c.text ? `, ${c.text}` : ""}${c.flag ? ", under review" : ""}`}
                onPointerMove={(e) => {
                  const box = grid.current?.getBoundingClientRect();
                  setHover({ r, c: ci, x: e.clientX - (box?.left ?? 0), y: e.clientY - (box?.top ?? 0) });
                }}
                onFocus={(e) => setHover({ r, c: ci, x: e.currentTarget.offsetLeft + cell, y: e.currentTarget.offsetTop })}
                onBlur={() => setHover(null)}
                onKeyDown={(e) => move(e, r, ci)}
                onClick={() => onSelect?.(row.id, c.date)}
              >
                <svg width={cell} height={cell} viewBox={`0 0 ${cell} ${cell}`} aria-hidden="true" focusable="false">
                  <Glyph status={c.status} x={0} y={0} s={cell} />
                </svg>
              </button>
            ))}
          </div>
        ))}
      </div>
      {hover && hr && hc ? (
        <ChartTooltip
          x={Math.min(hover.x + 14, width - 190)}
          y={hover.y + 28}
          containerWidth={width}
          title={`${hr.label} · ${shortDate(hc.date)}`}
          rows={[{ label: STATE_NAME[hc.status], value: hc.text ?? "No figure", color: STATE_FILL[hc.status] }]}
          footer={onSelect ? "Click to open this store-day" : undefined}
        />
      ) : null}
    </div>
  );
}
