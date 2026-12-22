import type { StoreDayStatus } from "../types/api";
import { Icon, type IconName } from "./icons";

export const STATUS_META: Record<StoreDayStatus, { icon: IconName; label: string; colour: string }> = {
  AWAITING: { icon: "awaiting", label: "Awaiting", colour: "#55607a" },
  PROVISIONAL: { icon: "provisional", label: "Provisional", colour: "#b45309" },
  FINAL: { icon: "final", label: "Final", colour: "#15803d" },
  QUARANTINED: { icon: "quarantined", label: "Quarantined", colour: "#b91c1c" },
};

/** Colour is always paired with an inline SVG icon and the status text. */
export function StatusBadge({ status }: { status: StoreDayStatus }) {
  const m = STATUS_META[status];
  return (
    <span className={`chip chip-${status.toLowerCase()}`} data-status={status}>
      <Icon name={m.icon} />
      {m.label}
    </span>
  );
}

export type ChipTone = "good" | "warn" | "bad" | "info" | "neutral";

/** A generic state chip (run, file, rule or severity states) with a consistent colour and icon per tone. */
export function StateChip({ tone, icon, children }: { tone: ChipTone; icon?: IconName; children: string }) {
  const name: IconName = icon ?? (tone === "good" ? "final" : tone === "bad" ? "quarantined" : tone === "warn" ? "provisional" : tone === "info" ? "info" : "awaiting");
  return (
    <span className={`chip chip-${tone}`}>
      <Icon name={name} />
      {children}
    </span>
  );
}

export function FlagBadges({ overdue, underReview, override }: { overdue?: boolean; underReview?: boolean; override?: boolean }) {
  return (
    <>
      {overdue ? <span className="badge flag"><Icon name="clock" /> Overdue</span> : null}
      {underReview ? <span className="badge flag"><Icon name="flag" /> Under review</span> : null}
      {override ? <span className="badge flag override"><Icon name="warning" /> Override</span> : null}
    </>
  );
}
