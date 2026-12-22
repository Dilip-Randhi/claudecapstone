import { useId } from "react";

export interface SegmentOption<T extends string> {
  value: T;
  label: string;
}

/** A small segmented control (radio-like buttons with a sliding thumb). */
export function SegmentedControl<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: SegmentOption<T>[];
  onChange: (v: T) => void;
  label: string;
}) {
  const id = useId();
  const idx = Math.max(0, options.findIndex((o) => o.value === value));
  return (
    <div className="seg" role="group" aria-label={label} style={{ ["--seg-n" as string]: options.length, ["--seg-i" as string]: idx }}>
      <span className="seg-thumb" aria-hidden="true" />
      {options.map((o) => (
        <button key={`${id}-${o.value}`} type="button" className="seg-btn" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export type ViewMode = "chart" | "table";

/** Chart / Table switch: every chart has a table twin (accessibility and exact values). */
export function ViewToggle({ value, onChange }: { value: ViewMode; onChange: (v: ViewMode) => void }) {
  return (
    <SegmentedControl
      label="View"
      value={value}
      onChange={onChange}
      options={[
        { value: "chart", label: "Chart" },
        { value: "table", label: "Table" },
      ]}
    />
  );
}
