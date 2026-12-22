import { useLocation } from "react-router-dom";

/** Router state carried from page to page so a detail page can send the user back to exactly where they were. */
export interface Carry {
  from?: string;
}

const isStoresUrl = (u: string | undefined): u is string => u !== undefined && (u === "/stores" || u.startsWith("/stores?"));
const isDetail = (p: string) => p.startsWith("/stores/") || p.startsWith("/lineage/");

/**
 * The state to pass on links that lead deeper (store-day, till, lineage). On a list page it is that page's own URL
 * (path + search, so date, filters, view and selection survive); on a detail page it is what was carried in.
 */
export function useCarry(): Carry {
  const loc = useLocation();
  const inherited = (loc.state as Carry | null)?.from;
  if (isDetail(loc.pathname)) return inherited ? { from: inherited } : {};
  return { from: `${loc.pathname}${loc.search}` };
}

/** Where the "Stores" breadcrumb goes: the exact Stores URL the user left (date, filters, view, selection). */
export function useStoresHref(fallbackDate?: string): string {
  const loc = useLocation();
  const from = (loc.state as Carry | null)?.from;
  if (isStoresUrl(from)) return from;
  return fallbackDate ? `/stores?date=${encodeURIComponent(fallbackDate)}` : "/stores";
}
