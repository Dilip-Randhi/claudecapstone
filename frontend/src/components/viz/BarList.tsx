import { useState } from "react";
import { ChartTooltip, type TooltipRow } from "./ChartTooltip";
import { Delta } from "./Delta";
import type { DeltaDirection } from "../../types/finance";
import { useWidth } from "./useChartBox";

export interface BarRow {
  key: string;
  label: string;
  sub?: string;
  /** Bar length (raw value on one scale). */
  value: number;
  /** The single number at the bar tip (formatted by the API). */
  valueText: string;
  delta?: { delta_label: string | null; direction: DeltaDirection | null; good: boolean | null };
  tooltip?: TooltipRow[];
  color?: string;
}

/**
 * Ranked horizontal bars (thin, value at the tip). Rows are buttons: click selects (cross-filter / drill-down),
 * hover lifts the row and shows its tooltip, keyboard focus does the same.
 */
export function BarList({
  rows,
  onSelect,
  activeKey,
  ariaLabel,
  color = "var(--series-1)",
}: {
  rows: BarRow[];
  onSelect?: (key: string) => void;
  activeKey?: string | null;
  ariaLabel: string;
  color?: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>(480);
  const [hover, setHover] = useState<{ key: string; x: number; y: number } | null>(null);
  const max = Math.max(1, ...rows.map((r) => r.value));
  const hovered = rows.find((r) => r.key === hover?.key);
  return (
    <div className="viz-barlist" ref={ref} role="list" aria-label={ariaLabel} onPointerLeave={() => setHover(null)}>
      {rows.map((r, i) => {
        const inner = (
          <>
            <span className="viz-bar-label">
              <span className="viz-bar-name">{r.label}</span>
              {r.sub ? <span className="viz-bar-sub">{r.sub}</span> : null}
            </span>
            <span className="viz-bar-track" aria-hidden="true">
              <span className="viz-bar-fill" style={{ width: `${(r.value / max) * 100}%`, background: r.color ?? color }} />
            </span>
            <span className="viz-bar-value">{r.valueText}</span>
            {r.delta?.delta_label ? <Delta label={r.delta.delta_label} direction={r.delta.direction} good={r.delta.good} note="n/a" /> : null}
          </>
        );
        const common = {
          className: `viz-bar-row${activeKey === r.key ? " is-active" : ""}${hover?.key === r.key ? " is-hover" : ""}`,
          style: { ["--i" as string]: i },
          onPointerMove: (e: React.PointerEvent<HTMLElement>) => {
            const box = (e.currentTarget.parentElement as HTMLElement).getBoundingClientRect();
            setHover({ key: r.key, x: e.clientX - box.left, y: e.clientY - box.top });
          },
          onFocus: (e: React.FocusEvent<HTMLElement>) => setHover({ key: r.key, x: e.currentTarget.offsetWidth / 2, y: e.currentTarget.offsetTop }),
          onBlur: () => setHover(null),
        };
        return (
          <div key={r.key} role="listitem">
            {onSelect ? (
              <button type="button" aria-pressed={activeKey === r.key} onClick={() => onSelect(r.key)} {...common}>
                {inner}
              </button>
            ) : (
              <div tabIndex={0} {...common}>
                {inner}
              </div>
            )}
          </div>
        );
      })}
      {hover && hovered?.tooltip ? <ChartTooltip x={Math.min(hover.x + 14, width - 8)} y={hover.y + 14} containerWidth={width} title={hovered.label} rows={hovered.tooltip} footer={onSelect ? "Click to filter" : undefined} /> : null}
    </div>
  );
}
