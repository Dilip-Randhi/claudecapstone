import { useState, type ReactNode } from "react";
import { ViewToggle, type ViewMode } from "./ViewToggle";

/**
 * Chart container: title and subtitle, optional controls, Chart/Table toggle and a legend slot. While data
 * refetches (`busy`) the previous render stays at reduced opacity: no skeleton, no layout jump.
 */
export function ChartCard({
  title,
  subtitle,
  controls,
  legend,
  chart,
  table,
  busy,
  footer,
  className,
  index = 0,
}: {
  title: string;
  subtitle?: string;
  controls?: ReactNode;
  legend?: ReactNode;
  chart: ReactNode;
  table?: ReactNode;
  busy?: boolean;
  footer?: ReactNode;
  className?: string;
  index?: number;
}) {
  const [view, setView] = useState<ViewMode>("chart");
  return (
    <figure className={`viz-card enter${className ? ` ${className}` : ""}`} style={{ ["--i" as string]: index }} aria-label={title} aria-busy={busy ? true : undefined}>
      <figcaption className="viz-card-head">
        <div>
          <h3 className="viz-card-title">{title}</h3>
          {subtitle ? <p className="viz-card-sub">{subtitle}</p> : null}
        </div>
        <div className="viz-card-controls">
          {controls}
          {table ? <ViewToggle value={view} onChange={setView} /> : null}
        </div>
      </figcaption>
      {legend}
      <div className={`viz-card-body${busy ? " is-busy" : ""}`}>{view === "table" && table ? table : chart}</div>
      {footer ? <div className="viz-card-foot">{footer}</div> : null}
    </figure>
  );
}
