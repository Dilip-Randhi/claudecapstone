import { STATUS_META } from "./StatusBadge";
import type { StoreDayStatus } from "../types/api";

const ORDER: StoreDayStatus[] = ["AWAITING", "PROVISIONAL", "FINAL", "QUARANTINED"];

export function Legend() {
  return (
    <ul className="legend" aria-label="Legend">
      {ORDER.map((s) => (
        <li key={s}>
          <span className="swatch" style={{ background: STATUS_META[s].colour }} aria-hidden="true" />
          <span aria-hidden="true">{STATUS_META[s].icon}</span> {STATUS_META[s].label}
        </li>
      ))}
    </ul>
  );
}
