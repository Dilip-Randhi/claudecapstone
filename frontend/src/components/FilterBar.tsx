import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Icon } from "./icons";
import { useAppState } from "../state/appState";
import { addDays } from "../utils/dates";
import type { Grain } from "../types/api";

const GRAINS: { value: Grain; label: string }[] = [
  { value: "day", label: "Per day" },
  { value: "week", label: "Per week" },
  { value: "month", label: "Per month" },
  { value: "quarter", label: "Per quarter" },
  { value: "year", label: "Per year" },
];

/** Source, Dataset (store), date range (only dates that have data) and grain: shared by every dashboard page. */
export function FilterBar() {
  const { dataset, setDataset, from, to, setRange, grain, setGrain } = useAppState();
  const dates = useQuery({ queryKey: ["dates"], queryFn: () => api.getDates() });
  const stores = useQuery({ queryKey: ["stores", "filter"], queryFn: () => api.listStores() });
  const list = dates.data?.dates.map((d) => d.date) ?? [];
  const lo = from ?? dates.data?.min ?? "";
  const hi = to ?? dates.data?.max ?? "";
  const min = dates.data?.min ?? "";
  const max = dates.data?.max ?? "";
  // A preset is offered only when it is a real sub-window of the data. Windows that reach back past the first
  // date with data are the same as "All data", so they are not shown as separate (and co-selected) buttons.
  const presets: { label: string; from: string | null; to: string | null }[] = max
    ? [3, 7, 30].flatMap((n) => {
        const start = addDays(max, -(n - 1));
        return start > min ? [{ label: `Last ${n} days`, from: start, to: max }] : [];
      })
    : [];
  presets.push({ label: "All data", from: null, to: null });
  const isAll = (from === null && to === null) || (from === min && to === max);
  const activeLabel = isAll ? "All data" : (presets.find((p) => p.from === from && p.to === to)?.label ?? null);
  return (
    <div className="filterbar" role="group" aria-label="Filters">
      <span className="filterbar-title">
        <Icon name="calendar" /> Context
      </span>
      <div className="presets" role="group" aria-label="Period presets">
        {presets.map((p) => {
          return (
            <button key={p.label} type="button" className="preset" aria-pressed={p.label === activeLabel} onClick={() => setRange(p.from, p.to)}>
              {p.label}
            </button>
          );
        })}
      </div>
      <label>
        Source
        <select disabled value="till" aria-label="Source">
          <option value="till">POS till files</option>
        </select>
      </label>
      <label>
        Dataset
        <select value={dataset} onChange={(e) => setDataset(e.target.value)}>
          <option value="">All stores</option>
          {(stores.data?.items ?? []).map((s) => (
            <option key={s.store_id} value={s.store_id}>
              {s.store_id} {s.store_name}
            </option>
          ))}
        </select>
      </label>
      <label>
        From
        <select value={lo} onChange={(e) => setRange(e.target.value, hi && e.target.value > hi ? e.target.value : hi || null)}>
          {list.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
      </label>
      <label>
        To
        <select value={hi} onChange={(e) => setRange(lo && e.target.value < lo ? e.target.value : lo || null, e.target.value)}>
          {list.map((d) => (
            <option key={d} value={d}>
              {d}
            </option>
          ))}
        </select>
      </label>
      <label>
        Group by
        <select value={grain} onChange={(e) => setGrain(e.target.value as Grain)}>
          {GRAINS.map((g) => (
            <option key={g.value} value={g.value}>
              {g.label}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
