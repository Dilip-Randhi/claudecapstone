import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useCarry, useStoresHref } from "../state/useCarry";

export interface Crumb {
  label: string;
  to?: string;
  /** Extra router state for this crumb (merged over the carried state). */
  state?: Record<string, unknown>;
}

/** Generic breadcrumb trail; the last item is the current page. */
export function Breadcrumbs({ items }: { items: Crumb[] }) {
  const carry = useCarry();
  return (
    <nav aria-label="Breadcrumb" className="crumbs">
      <ol>
        {items.map((c, i) => {
          const last = i === items.length - 1;
          return (
            <li key={`${i}-${c.label}`}>
              {c.to && !last ? (
                <Link to={c.to} state={{ ...carry, ...c.state }}>
                  {c.label}
                </Link>
              ) : (
                <span aria-current={last ? "page" : undefined}>{c.label}</span>
              )}
            </li>
          );
        })}
      </ol>
    </nav>
  );
}

/**
 * Stores / S001 Mumbai / 2026-12-05 [/ tail...]: used on store-day, till and lineage pages. "Stores" returns to
 * the exact Stores view the user left; the store crumb reopens that store on the Stores page.
 */
export function StoreBreadcrumbs({ store, date, tail = [] }: { store: string; date: string; tail?: Crumb[] }) {
  const stores = useQuery({ queryKey: ["stores", "filter"], queryFn: () => api.listStores() });
  const storesHref = useStoresHref(date);
  const name = stores.data?.items.find((s) => s.store_id === store)?.store_name;
  const items: Crumb[] = [
    { label: "Stores", to: storesHref, state: { restoreScroll: true } },
    { label: name ? `${store} ${name}` : store, to: `/stores?date=${encodeURIComponent(date)}&store=${encodeURIComponent(store)}` },
    { label: date, to: tail.length ? `/stores/${store}/${date}` : undefined },
    ...tail,
  ];
  return <Breadcrumbs items={items} />;
}
