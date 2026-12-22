import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { GeoJsonObject } from "geojson";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { CircleMarker, GeoJSON, MapContainer, TileLayer, Tooltip } from "react-leaflet";
import { Link, useLocation, useNavigationType, useSearchParams } from "react-router-dom";
import { api } from "../api";
import indiaRaw from "../assets/india.geojson?raw";
import { Money } from "../components/Money";
import { PageHeader } from "../components/PageHeader";
import { FlagBadges, STATUS_META, StatusBadge } from "../components/StatusBadge";
import { ErrorState, LoadingState } from "../components/states";
import { Icon } from "../components/icons";
import { SegmentedControl } from "../components/viz";
import { useCarry } from "../state/useCarry";
import type { StoreDayStatus, StoreNode } from "../types/api";
import { CHART } from "../utils/chart";

const INDIA = JSON.parse(indiaRaw) as GeoJsonObject;
const SCROLL_KEY = "posrecon.scroll.stores";
const STATES: StoreDayStatus[] = ["FINAL", "PROVISIONAL", "QUARANTINED", "AWAITING"];
type View = "map" | "table";
type SortKey = "store" | "region" | "state" | "tills" | "collected" | "txn";
const SORTS: SortKey[] = ["store", "region", "state", "tills", "collected", "txn"];

function useOnline(): boolean {
  const [online, setOnline] = useState(typeof navigator === "undefined" ? false : navigator.onLine);
  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);
  return online;
}

/** Remember the scroll position of this list and restore it when the user comes back (browser back or breadcrumb). */
function useScrollMemory(ready: boolean) {
  const nav = useNavigationType();
  const loc = useLocation();
  const restored = useRef(false);
  useEffect(() => {
    let raf = 0;
    const save = () => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        try {
          sessionStorage.setItem(SCROLL_KEY, String(window.scrollY));
        } catch {
          /* storage unavailable */
        }
      });
    };
    window.addEventListener("scroll", save, { passive: true });
    return () => {
      window.removeEventListener("scroll", save);
      cancelAnimationFrame(raf);
    };
  }, []);
  useLayoutEffect(() => {
    if (!ready || restored.current) return;
    restored.current = true;
    const wanted = nav === "POP" || (loc.state as { restoreScroll?: boolean } | null)?.restoreScroll === true;
    if (!wanted) return;
    const y = Number(sessionStorage.getItem(SCROLL_KEY) ?? 0);
    if (y > 0) window.scrollTo(0, y);
  }, [ready, nav, loc.state]);
}

export function StoresPage() {
  const [sp, setSp] = useSearchParams();
  const carry = useCarry();
  const online = useOnline();
  const date = sp.get("date") ?? "";
  const region = sp.get("region") ?? "";
  const state = (STATES as string[]).includes(sp.get("state") ?? "") ? (sp.get("state") as StoreDayStatus) : null;
  const text = sp.get("q") ?? "";
  const view: View = sp.get("view") === "table" ? "table" : "map";
  const selected = sp.get("store") ?? "";
  const sort: SortKey = (SORTS as string[]).includes(sp.get("sort") ?? "") ? (sp.get("sort") as SortKey) : "store";
  const dir = sp.get("dir") === "desc" ? "desc" : "asc";
  const set = (changes: Record<string, string | null>, replace = true) =>
    setSp(
      (prev) => {
        const n = new URLSearchParams(prev);
        for (const [k, v] of Object.entries(changes)) {
          if (v) n.set(k, v);
          else n.delete(k);
        }
        return n;
      },
      { replace },
    );

  const storesQ = useQuery({ queryKey: ["stores", date || null], queryFn: () => api.listStores(date || undefined), placeholderData: keepPreviousData });
  const effDate = storesQ.data?.date ?? (date || undefined);
  const salesQ = useQuery({
    queryKey: ["sales", effDate, region],
    queryFn: () => api.getSales({ date: effDate, region: region || undefined }),
    enabled: effDate !== undefined,
    placeholderData: keepPreviousData,
  });
  useScrollMemory(storesQ.data !== undefined);

  const all = useMemo(() => storesQ.data?.items ?? [], [storesQ.data]);
  const regions = useMemo(() => [...new Set(all.map((s) => s.region))].sort(), [all]);
  const scoped = useMemo(() => {
    const t = text.trim().toLowerCase();
    return all.filter((s) => (!region || s.region === region) && (!t || `${s.store_id} ${s.store_name} ${s.city}`.toLowerCase().includes(t)));
  }, [all, region, text]);
  const counts = useMemo(() => {
    const c: Record<StoreDayStatus, number> = { FINAL: 0, PROVISIONAL: 0, QUARANTINED: 0, AWAITING: 0 };
    for (const s of scoped) c[s.status] += 1;
    return c;
  }, [scoped]);
  const shown = useMemo(() => {
    const list = state ? scoped.filter((s) => s.status === state) : scoped;
    const val = (s: StoreNode): string | number => {
      switch (sort) {
        case "region":
          return `${s.region}${s.store_id}`;
        case "state":
          return STATES.indexOf(s.status);
        case "tills":
          return s.tills_reported;
        case "collected":
          return s.collected_paise ?? -1;
        case "txn":
          return s.txn_count ?? -1;
        default:
          return s.store_id;
      }
    };
    const sorted = [...list].sort((a, b) => {
      const x = val(a);
      const y = val(b);
      return x < y ? -1 : x > y ? 1 : a.store_id < b.store_id ? -1 : 1;
    });
    return dir === "desc" ? sorted.reverse() : sorted;
  }, [scoped, state, sort, dir]);
  const pick = all.find((s) => s.store_id === selected);

  return (
    <section className="stores">
      <PageHeader title="Stores" sub="Where every store stands for a business day: state, collected amount and tills reported." />
      <div className="stores-bar enter" role="group" aria-label="Store filters">
        <label>
          Business date
          <input type="date" value={effDate ?? ""} onChange={(e) => set({ date: e.target.value || null, store: null })} />
        </label>
        <label>
          Region
          <select value={region} onChange={(e) => set({ region: e.target.value || null })}>
            <option value="">All regions</option>
            {regions.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </label>
        <label className="grow">
          Search stores
          <input type="search" placeholder="Store id, name or city" value={text} onChange={(e) => set({ q: e.target.value || null })} />
        </label>
        <SegmentedControl label="View" value={view} onChange={(v) => set({ view: v === "map" ? null : v })} options={[{ value: "map", label: "Map" }, { value: "table", label: "Table" }]} />
      </div>
      <div className="chips enter" role="group" aria-label="Filter by state" style={{ ["--i" as string]: 1 }}>
        <button type="button" className="statechip" aria-pressed={state === null} onClick={() => set({ state: null })}>
          All <span className="statechip-n">{scoped.length}</span>
        </button>
        {STATES.map((s) => (
          <button key={s} type="button" className={`statechip chip-${s.toLowerCase()}`} aria-pressed={state === s} onClick={() => set({ state: state === s ? null : s })}>
            <Icon name={STATUS_META[s].icon} size={13} />
            {STATUS_META[s].label} <span className="statechip-n">{counts[s]}</span>
          </button>
        ))}
      </div>
      {storesQ.isPending ? <LoadingState label="Loading stores" /> : null}
      {storesQ.error && !storesQ.data ? <ErrorState error={storesQ.error} onRetry={() => void storesQ.refetch()} /> : null}
      {storesQ.data ? (
        <div className={`stores-grid${pick ? " has-pick" : ""}${storesQ.isFetching ? " is-busy" : ""}`}>
          <div className="stores-main">
            {shown.length === 0 ? (
              <div className="state empty">
                <Icon name="empty" size={36} className="state-icon" />
                <span>No stores match these filters.</span>
                <button type="button" onClick={() => set({ state: null, q: null, region: null })}>
                  Clear filters
                </button>
              </div>
            ) : view === "map" ? (
              <div className="map-box" role="region" aria-label="Map of stores coloured by state">
                <MapContainer center={[22, 79]} zoom={4} style={{ height: "100%", width: "100%" }} scrollWheelZoom>
                  {online ? <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" attribution="© OpenStreetMap contributors" opacity={0.5} /> : null}
                  <GeoJSON data={INDIA} attribution="India outline: Survey of India state map via DataMeet (MIT), simplified" style={{ color: CHART.landStroke, weight: 1.5, fillColor: CHART.land, fillOpacity: 0.7 }} />
                  {shown.map((s) => (
                    <CircleMarker
                      key={`${s.store_id}-${s.store_id === selected}`}
                      center={[s.latitude, s.longitude]}
                      radius={s.store_id === selected ? 14 : 10}
                      pathOptions={{ color: s.store_id === selected ? CHART.brand : CHART.outline, weight: s.store_id === selected ? 3 : 1, fillColor: STATUS_META[s.status].colour, fillOpacity: 0.9 }}
                      eventHandlers={{ click: () => set({ store: s.store_id === selected ? null : s.store_id }) }}
                    >
                      <Tooltip direction="top" offset={[0, -8]}>
                        <StoreTip s={s} />
                      </Tooltip>
                    </CircleMarker>
                  ))}
                </MapContainer>
              </div>
            ) : (
              <StoreTable rows={shown} selected={selected} sort={sort} dir={dir} date={storesQ.data.date} onSort={(k) => set({ sort: k, dir: sort === k && dir === "asc" ? "desc" : null })} onPick={(id) => set({ store: id === selected ? null : id })} />
            )}
          </div>
          <aside className="side stores-side" aria-label="Needs attention and totals">
            {pick ? (
              <StorePanel s={pick} date={storesQ.data.date} carry={carry} onClose={() => set({ store: null })} />
            ) : (
              <DaySummary items={scoped} date={storesQ.data.date} sales={salesQ.data} loading={salesQ.isPending} error={salesQ.error} onPick={(id) => set({ store: id })} />
            )}
          </aside>
        </div>
      ) : null}
    </section>
  );
}

function StoreTip({ s }: { s: StoreNode }) {
  return (
    <div className="storetip">
      <strong>
        {s.store_id} {s.store_name}
      </strong>
      <br />
      {STATUS_META[s.status].label}
      {s.reasons.length ? ` (${s.reasons.join(", ")})` : ""}
      {s.restated_after_final ? " · Restated after FINAL" : ""}
      <br />
      {s.collected ? (
        <>
          Collected {s.collected}
          <br />
          Cash {s.cash} · Card {s.card} · UPI {s.upi}
        </>
      ) : (
        <>Collected: nothing published yet</>
      )}
      <br />
      Tills {s.tills_reported}/{s.tills_expected}
    </div>
  );
}

function StorePanel({ s, date, carry, onClose }: { s: StoreNode; date: string; carry: { from?: string }; onClose: () => void }) {
  return (
    <div className="store-panel" key={s.store_id}>
      <div className="store-panel-head">
        <div>
          <h2>
            {s.store_id} {s.store_name}
          </h2>
          <p className="muted">
            {s.city} · {s.region}
          </p>
        </div>
        <button type="button" className="panel-close" onClick={onClose} aria-label="Close store panel">
          <Icon name="cross" size={14} />
        </button>
      </div>
      <p>
        <StatusBadge status={s.status} /> <FlagBadges overdue={s.overdue} underReview={s.under_review} override={s.is_override} />
        {s.restated_after_final ? (
          <span className="badge flag">
            <Icon name="flag" /> Restated after FINAL
          </span>
        ) : null}
      </p>
      {s.status === "QUARANTINED" && s.collected ? <p className="muted">Held back: the figure below is the last one published and is not counted in totals.</p> : null}
      <dl className="totals panel-figures">
        <dt>Collected on {date}</dt>
        <dd className="panel-big">
          <Money value={s.collected} paise={s.collected_paise} />
        </dd>
        <dt>Cash</dt>
        <dd>
          <Money value={s.cash} />
        </dd>
        <dt>Card</dt>
        <dd>
          <Money value={s.card} />
        </dd>
        <dt>UPI</dt>
        <dd>
          <Money value={s.upi} />
        </dd>
        <dt>Transactions</dt>
        <dd>{s.txn_count ?? "-"}</dd>
        <dt>Tills reported</dt>
        <dd>
          {s.tills_reported}/{s.tills_expected}
        </dd>
      </dl>
      <div className="panel-actions">
        <Link className="btn-primary" to={`/stores/${s.store_id}/${date}`} state={carry}>
          Open store-day
        </Link>
        {s.current_version !== null ? (
          <Link className="btn-ghost" to={`/lineage/${s.store_id}/${date}`} state={carry}>
            Lineage
          </Link>
        ) : null}
        {s.open_case_id !== null ? (
          <Link className="btn-ghost" to={`/quarantine/${s.open_case_id}`}>
            Case #{s.open_case_id}
          </Link>
        ) : null}
      </div>
    </div>
  );
}

function DaySummary({ items, date, sales, loading, error, onPick }: { items: StoreNode[]; date: string; sales: import("../types/api").SalesResponse | undefined; loading: boolean; error: unknown; onPick: (id: string) => void }) {
  const lists: { title: string; icon: "quarantined" | "clock" | "flag"; rows: StoreNode[] }[] = [
    { title: "Quarantined", icon: "quarantined", rows: items.filter((s) => s.status === "QUARANTINED" && !s.reasons.includes("R08")) },
    { title: "Conflicting resend", icon: "quarantined", rows: items.filter((s) => s.status === "QUARANTINED" && s.reasons.includes("R08")) },
    { title: "Overdue", icon: "clock", rows: items.filter((s) => s.overdue) },
    { title: "Restated after FINAL", icon: "flag", rows: items.filter((s) => s.restated_after_final) },
  ];
  return (
    <div>
      <h2>Totals</h2>
      <p className="muted side-hint">Select a store on the {"map or in the table"} to see its figures.</p>
      {loading ? <LoadingState /> : null}
      {error ? <ErrorState error={error} /> : null}
      {sales ? (
        <dl className="totals">
          <dt>Net published, provisional</dt>
          <dd>
            <Money value={sales.totals.provisional} paise={sales.totals.provisional_paise} />
          </dd>
          <dt>Net published, final</dt>
          <dd>
            <Money value={sales.totals.final} paise={sales.totals.final_paise} />
          </dd>
          <dt>Held back (store-days)</dt>
          <dd>{sales.totals.held_back_store_days}</dd>
        </dl>
      ) : null}
      <h2>Needs attention</h2>
      {lists.map((l) => (
        <div className="attention" key={l.title}>
          <h3>
            <Icon name={l.icon} size={14} /> {l.title} ({l.rows.length})
          </h3>
          {l.rows.length === 0 ? (
            <p className="muted">None</p>
          ) : (
            <ul>
              {l.rows.map((s) => (
                <li key={s.store_id}>
                  <button type="button" className="link" onClick={() => onPick(s.store_id)}>
                    {s.store_id} {s.store_name}
                  </button>
                  {s.reasons.length ? ` ${s.reasons.join(", ")}` : ""}
                </li>
              ))}
            </ul>
          )}
        </div>
      ))}
      <p className="muted side-hint">Business date {date}</p>
    </div>
  );
}

function StoreTable({ rows, selected, sort, dir, date, onSort, onPick }: { rows: StoreNode[]; selected: string; sort: SortKey; dir: "asc" | "desc"; date: string; onSort: (k: SortKey) => void; onPick: (id: string) => void }) {
  const carry = useCarry();
  const head = (k: SortKey, label: string, num = false) => (
    <th scope="col" className={num ? "num" : undefined} aria-sort={sort === k ? (dir === "asc" ? "ascending" : "descending") : "none"}>
      <button type="button" className="sortbtn" onClick={() => onSort(k)}>
        {label}
        <span className="sort-ind" aria-hidden="true">
          {sort === k ? (dir === "asc" ? "▲" : "▼") : ""}
        </span>
      </button>
    </th>
  );
  return (
    <div className="table-wrap">
      <table className="table stores-table">
        <caption className="sr-only">Stores on {date}</caption>
        <thead>
          <tr>
            {head("store", "Store")}
            {head("region", "Region")}
            {head("state", "State")}
            {head("tills", "Tills", true)}
            {head("collected", "Collected", true)}
            {head("txn", "Transactions", true)}
          </tr>
        </thead>
        <tbody>
          {rows.map((s) => (
            <tr key={s.store_id} className={s.store_id === selected ? "is-selected" : undefined} onClick={() => onPick(s.store_id)}>
              <td>
                <Link to={`/stores/${s.store_id}/${date}`} state={carry} onClick={(e) => e.stopPropagation()}>
                  {s.store_id} {s.store_name}
                </Link>
              </td>
              <td>{s.region}</td>
              <td>
                <StatusBadge status={s.status} /> <FlagBadges overdue={s.overdue} underReview={s.under_review} override={s.is_override} />
              </td>
              <td className="num">
                {s.tills_reported}/{s.tills_expected}
              </td>
              <td className="num">
                <Money value={s.collected} paise={s.collected_paise} />
              </td>
              <td className="num">{s.txn_count ?? "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
