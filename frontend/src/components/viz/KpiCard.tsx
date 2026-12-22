import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import type { DeltaDirection, SparkPoint } from "../../types/finance";
import { Delta } from "./Delta";
import { InfoTip } from "./InfoTip";
import { Sparkline } from "./Sparkline";

/** The change fields every API KPI carries; pass the KPI object itself. */
export interface KpiDelta {
  delta_label: string | null;
  direction: DeltaDirection | null;
  good: boolean | null;
}

/**
 * Executive KPI card: label with a definition tooltip, the figure, change versus the previous period, a
 * sparkline and a plain-words line. Clickable (router link or handler) when it leads somewhere.
 * `value` is already formatted by the API.
 */
export function KpiCard({
  label,
  value,
  hero,
  delta,
  deltaNote,
  spark,
  sparkColor,
  meaning,
  info,
  to,
  onClick,
  active,
  tone,
  children,
  index = 0,
}: {
  label: string;
  value: string | null;
  hero?: boolean;
  delta?: KpiDelta | null;
  deltaNote?: string;
  spark?: SparkPoint[];
  sparkColor?: string;
  meaning?: ReactNode;
  info?: string;
  to?: string;
  onClick?: () => void;
  active?: boolean;
  tone?: "good" | "warn" | "bad";
  children?: ReactNode;
  index?: number;
}) {
  const body = (
    <>
      <span className="kpi2-label">{label}</span>
      <span className="kpi2-value">{value ?? "-"}</span>
      {delta !== undefined ? (
        <span className="kpi2-delta">
          <Delta label={delta?.delta_label} direction={delta?.direction} good={delta?.good} note={deltaNote} />
          {delta?.delta_label && deltaNote ? <span className="kpi2-delta-note">{deltaNote}</span> : null}
        </span>
      ) : null}
      {spark && spark.length > 1 ? <Sparkline points={spark} label={`${label} trend`} color={sparkColor} /> : null}
      {children}
      {meaning ? <span className="kpi2-meaning">{meaning}</span> : null}
    </>
  );
  const cls = `kpi2${hero ? " is-hero" : ""}${active ? " is-active" : ""}${tone ? ` tone-${tone}` : ""}${to || onClick ? " is-link" : ""} enter`;
  return (
    <article className={cls} style={{ ["--i" as string]: index }}>
      {to ? (
        <Link to={to} className="kpi2-main">
          {body}
        </Link>
      ) : onClick ? (
        <button type="button" className="kpi2-main" onClick={onClick} aria-pressed={active}>
          {body}
        </button>
      ) : (
        <div className="kpi2-main">{body}</div>
      )}
      {info ? <InfoTip text={info} label={label} /> : null}
    </article>
  );
}
