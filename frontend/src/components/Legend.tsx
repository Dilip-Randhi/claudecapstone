import { STATUS_META, StatusBadge } from "./StatusBadge";
import type { StoreDayStatus } from "../types/api";

const ORDER: StoreDayStatus[] = ["AWAITING", "PROVISIONAL", "FINAL", "QUARANTINED"];

export function Legend() {
  return (
    <ul className="legend" aria-label="Legend">
      {ORDER.map((s) => (
        <li key={s} title={STATUS_META[s].label}>
          <StatusBadge status={s} />
        </li>
      ))}
    </ul>
  );
}
