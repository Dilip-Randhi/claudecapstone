export interface LegendItem {
  key: string;
  label: string;
  color: string;
  /** Mirrors the mark: a rect for bars and areas, a line for lines. */
  shape?: "rect" | "line";
}

/** Legend that doubles as a series filter: click to hide a series, click again to bring it back. */
export function ChartLegend({
  items,
  hidden,
  onToggle,
  label = "Legend",
}: {
  items: LegendItem[];
  hidden?: ReadonlySet<string>;
  onToggle?: (key: string) => void;
  label?: string;
}) {
  return (
    <ul className="viz-legend" aria-label={label}>
      {items.map((i) => {
        const off = hidden?.has(i.key) ?? false;
        const key = <span className={`viz-legend-key is-${i.shape ?? "rect"}`} style={{ background: i.color }} aria-hidden="true" />;
        return (
          <li key={i.key}>
            {onToggle ? (
              <button type="button" className={`viz-legend-btn${off ? " is-off" : ""}`} aria-pressed={!off} onClick={() => onToggle(i.key)}>
                {key}
                {i.label}
              </button>
            ) : (
              <span className="viz-legend-btn">
                {key}
                {i.label}
              </span>
            )}
          </li>
        );
      })}
    </ul>
  );
}
