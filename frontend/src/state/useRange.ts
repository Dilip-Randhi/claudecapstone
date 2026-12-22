import { useAppState } from "./appState";
import type { RangeQuery } from "../types/api";

/** The shared filters as an API query (and a stable react-query key part). */
export function useRange(): RangeQuery {
  const { dataset, from, to } = useAppState();
  return { from: from ?? undefined, to: to ?? undefined, store: dataset || undefined };
}
