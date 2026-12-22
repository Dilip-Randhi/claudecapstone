import type { ReactNode } from "react";

/** A white rounded KPI card: label, value and an optional hint. Values are shown as the API gives them. */
export function Kpi({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: "good" | "warn" | "bad" | "info" }) {
  return (
    <div className={`kpi${tone ? ` kpi-${tone}` : ""}`}>
      <div className="kpi-label">{label}</div>
      <div className="kpi-value">{value}</div>
      {hint ? <div className="kpi-hint">{hint}</div> : null}
    </div>
  );
}

/** A circular health score (CSS conic gradient) with the value in the middle. */
export function ScoreRing({ tenths, label }: { tenths: number; label: string }) {
  const pct = tenths / 10;
  return (
    <div className="ring-wrap">
      <div className="ring" style={{ background: `conic-gradient(var(--brand) ${pct * 3.6}deg, var(--surface-3) 0deg)` }} role="img" aria-label={`${label} ${pct.toFixed(1)} percent`}>
        <div className="ring-inner">{Math.round(pct)}</div>
      </div>
      <div className="kpi-label">{label}</div>
    </div>
  );
}

/** A horizontal bar for a 0..1000 tenths score; the number is always shown next to it. */
export function ScoreBar({ tenths, text }: { tenths: number; text: string }) {
  const tone = tenths >= 950 ? "good" : tenths >= 800 ? "warn" : "bad";
  return (
    <span className="scorebar">
      <span className="scorebar-track" aria-hidden="true">
        <span className={`scorebar-fill ${tone}`} style={{ width: `${Math.min(100, tenths / 10)}%` }} />
      </span>
      <span className="scorebar-text">{text}</span>
    </span>
  );
}
