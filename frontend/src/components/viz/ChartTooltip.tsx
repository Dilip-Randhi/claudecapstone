import type { ReactNode } from "react";

export interface TooltipRow {
  label: string;
  value: string;
  /** Series colour; drawn as a short line key beside the label (never colours the text). */
  color?: string;
}

/**
 * The one tooltip every chart uses: value leads (strong), label follows (secondary). Positioned inside a
 * `position: relative` chart container at (x, y); flips to the left of the pointer near the right edge.
 * Text goes through React text nodes only (labels are untrusted data).
 */
export function ChartTooltip({
  x,
  y,
  containerWidth,
  title,
  rows,
  footer,
}: {
  x: number;
  y: number;
  containerWidth: number;
  title?: string;
  rows: TooltipRow[];
  footer?: ReactNode;
}) {
  const flip = x > containerWidth * 0.6;
  return (
    <div
      className={`viz-tip${flip ? " is-flipped" : ""}`}
      style={{ left: x, top: Math.max(0, y) }}
      role="status"
      data-testid="chart-tooltip"
    >
      {title ? <div className="viz-tip-title">{title}</div> : null}
      {rows.map((r) => (
        <div className="viz-tip-row" key={r.label}>
          {r.color ? <span className="viz-tip-key" style={{ background: r.color }} aria-hidden="true" /> : null}
          <span className="viz-tip-value">{r.value}</span>
          <span className="viz-tip-label">{r.label}</span>
        </div>
      ))}
      {footer ? <div className="viz-tip-foot">{footer}</div> : null}
    </div>
  );
}
