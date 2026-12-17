/** Shows a pre-formatted rupee string from the API. Never formats or computes; null shows a dash. */
export function Money({ value, paise }: { value: string | null | undefined; paise?: number | null }) {
  if (value === null || value === undefined) return <span className="muted">-</span>;
  return (
    <span className="money" title={paise === undefined || paise === null ? undefined : `${paise} paise`}>
      {value}
    </span>
  );
}
