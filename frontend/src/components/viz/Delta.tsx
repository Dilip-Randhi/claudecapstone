import type { DeltaDirection } from "../../types/finance";

/**
 * A period-over-period change: arrow icon + signed label ("+12.3%"), coloured by whether the direction is
 * good for the business (green), bad (red) or neutral (grey). Colour never carries the meaning alone.
 */
export function Delta({
  label,
  direction,
  good,
  note,
}: {
  label: string | null | undefined;
  direction: DeltaDirection | null | undefined;
  good: boolean | null | undefined;
  note?: string;
}) {
  if (!label || !direction) {
    return <span className="viz-delta is-none">{note ?? "No earlier period to compare"}</span>;
  }
  const tone = good === null || good === undefined ? "neutral" : good ? "good" : "bad";
  const word = direction === "up" ? "Up" : direction === "down" ? "Down" : "Unchanged";
  return (
    <span className={`viz-delta is-${tone}`} title={note}>
      <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true" focusable="false">
        {direction === "up" ? <path d="M6 10V2M2.5 5.5 6 2l3.5 3.5" /> : direction === "down" ? <path d="M6 2v8M2.5 6.5 6 10l3.5-3.5" /> : <path d="M2 6h8" />}
      </svg>
      <span className="sr-only">{word} </span>
      {label}
    </span>
  );
}
