// Display helpers only. The UI never computes figures: it shows the strings and integers the API gives it.
// formatPaise exists for the mock layer (which stands in for the API) and for chart axis ticks.

export function formatPaise(paise: number): string {
  const negative = paise < 0;
  const abs = Math.abs(paise);
  const rupees = Math.trunc(abs / 100);
  const frac = String(abs % 100).padStart(2, "0");
  const s = String(rupees);
  let grouped = s;
  if (s.length > 3) {
    const head = s.slice(0, -3);
    const tail = s.slice(-3);
    grouped = head.replace(/\B(?=(\d{2})+(?!\d))/g, ",") + "," + tail;
  }
  return `${negative ? "-" : ""}₹${grouped}.${frac}`;
}

/** Axis tick label such as "₹4.5L" for an integer paise value (display only). */
export function compactPaise(paise: number): string {
  const rupees = paise / 100;
  if (rupees >= 1e7) return `₹${(rupees / 1e7).toFixed(1)}Cr`;
  if (rupees >= 1e5) return `₹${(rupees / 1e5).toFixed(1)}L`;
  return `₹${Math.round(rupees)}`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "-";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toISOString().replace("T", " ").slice(0, 16) + " UTC";
}

export function formatAge(hours: number): string {
  return hours >= 48 ? `${Math.floor(hours / 24)}d` : `${hours}h`;
}

/** Integer tenths of a percent from the API (997) as a display string ("99.7%"). */
export function formatPct10(tenths: number): string {
  return `${Math.trunc(tenths / 10)}.${tenths % 10}%`;
}
