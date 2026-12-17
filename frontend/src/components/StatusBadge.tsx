import type { StoreDayStatus } from "../types/api";

export const STATUS_META: Record<StoreDayStatus, { icon: string; label: string; colour: string }> = {
  AWAITING: { icon: "○", label: "Awaiting", colour: "#6b7280" },
  PROVISIONAL: { icon: "◐", label: "Provisional", colour: "#b45309" },
  FINAL: { icon: "✓", label: "Final", colour: "#15803d" },
  QUARANTINED: { icon: "✗", label: "Quarantined", colour: "#b91c1c" },
};

/** Colour is always paired with an icon and the status text. */
export function StatusBadge({ status }: { status: StoreDayStatus }) {
  const m = STATUS_META[status];
  return (
    <span className="badge" style={{ borderColor: m.colour, color: m.colour }} data-status={status}>
      <span aria-hidden="true">{m.icon}</span> {m.label}
    </span>
  );
}

export function FlagBadges({ overdue, underReview, override }: { overdue?: boolean; underReview?: boolean; override?: boolean }) {
  return (
    <>
      {overdue ? <span className="badge flag">⏱ Overdue</span> : null}
      {underReview ? <span className="badge flag">⚑ Under review</span> : null}
      {override ? <span className="badge flag override">⚠ Override</span> : null}
    </>
  );
}
