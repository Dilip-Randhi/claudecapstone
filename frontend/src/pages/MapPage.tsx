import { useQuery } from "@tanstack/react-query";
import type { GeoJsonObject } from "geojson";
import { useEffect, useState } from "react";
import { CircleMarker, GeoJSON, MapContainer, TileLayer, Tooltip } from "react-leaflet";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import indiaRaw from "../assets/india.geojson?raw";
import { DataTable } from "../components/DataTable";
import { Legend } from "../components/Legend";
import { Money } from "../components/Money";
import { FlagBadges, STATUS_META, StatusBadge } from "../components/StatusBadge";
import { ErrorState, LoadingState } from "../components/states";
import { useAppState } from "../state/appState";
import type { StoreNode } from "../types/api";

const INDIA = JSON.parse(indiaRaw) as GeoJsonObject;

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

function attention(stores: StoreNode[]) {
  return {
    quarantined: stores.filter((s) => s.status === "QUARANTINED" && !s.reasons.includes("R08")),
    conflicting: stores.filter((s) => s.status === "QUARANTINED" && s.reasons.includes("R08")),
    overdue: stores.filter((s) => s.overdue),
    restated: stores.filter((s) => s.restated_after_final),
  };
}

export function MapPage() {
  const { date, setDate, region, setRegion } = useAppState();
  const nav = useNavigate();
  const online = useOnline();
  const storesQ = useQuery({ queryKey: ["stores", date], queryFn: () => api.listStores(date ?? undefined) });
  const effDate = storesQ.data?.date ?? date ?? undefined;
  const salesQ = useQuery({
    queryKey: ["sales", effDate, region],
    queryFn: () => api.getSales({ date: effDate, region: region || undefined }),
    enabled: effDate !== undefined,
  });

  const all = storesQ.data?.items ?? [];
  const regions = [...new Set(all.map((s) => s.region))].sort();
  const stores = region ? all.filter((s) => s.region === region) : all;
  const att = attention(stores);

  return (
    <section className="map-page">
      <div className="toolbar">
        <h1>Store map</h1>
        <label>
          Business date
          <input type="date" value={effDate ?? ""} onChange={(e) => setDate(e.target.value || null)} />
        </label>
        <label>
          Region
          <select value={region} onChange={(e) => setRegion(e.target.value)}>
            <option value="">All regions</option>
            {regions.map((r) => (
              <option key={r} value={r}>
                {r}
              </option>
            ))}
          </select>
        </label>
        <Legend />
      </div>
      {storesQ.isPending ? <LoadingState label="Loading stores" /> : null}
      {storesQ.error ? <ErrorState error={storesQ.error} onRetry={() => void storesQ.refetch()} /> : null}
      {storesQ.data ? (
        <div className="map-grid">
          <div className="map-box" role="region" aria-label="Map of stores coloured by state">
            <MapContainer center={[22, 79]} zoom={4} style={{ height: "100%", width: "100%" }} scrollWheelZoom>
              {online ? <TileLayer url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" attribution="© OpenStreetMap contributors" opacity={0.5} /> : null}
              <GeoJSON data={INDIA} attribution="India outline: Survey of India state map via DataMeet (MIT), simplified" style={{ color: "#475569", weight: 1.5, fillColor: "#e2e8f0", fillOpacity: 0.6 }} />
              {stores.map((s) => (
                <CircleMarker
                  key={s.store_id}
                  center={[s.latitude, s.longitude]}
                  radius={10}
                  pathOptions={{ color: "#111827", weight: 1, fillColor: STATUS_META[s.status].colour, fillOpacity: 0.9 }}
                  eventHandlers={{ click: () => nav(`/stores/${s.store_id}/${storesQ.data.date}`) }}
                >
                  <Tooltip>
                    <strong>
                      {s.store_id} {s.store_name}
                    </strong>
                    <br />
                    {STATUS_META[s.status].icon} {STATUS_META[s.status].label}
                    {s.reasons.length ? ` (${s.reasons.join(", ")})` : ""}
                    <br />
                    Tills {s.tills_reported}/{s.tills_expected}
                  </Tooltip>
                </CircleMarker>
              ))}
            </MapContainer>
          </div>
          <aside className="side" aria-label="Needs attention and totals">
            <h2>Totals</h2>
            {salesQ.isPending ? <LoadingState /> : null}
            {salesQ.error ? <ErrorState error={salesQ.error} /> : null}
            {salesQ.data ? (
              <dl className="totals">
                <dt>Net published, provisional</dt>
                <dd>
                  <Money value={salesQ.data.totals.provisional} paise={salesQ.data.totals.provisional_paise} />
                </dd>
                <dt>Net published, final</dt>
                <dd>
                  <Money value={salesQ.data.totals.final} paise={salesQ.data.totals.final_paise} />
                </dd>
                <dt>Held back (store-days)</dt>
                <dd>{salesQ.data.totals.held_back_store_days}</dd>
              </dl>
            ) : null}
            <h2>Needs attention</h2>
            <AttentionList title="✗ Quarantined" items={att.quarantined} date={storesQ.data.date} />
            <AttentionList title="✗ Conflicting resend" items={att.conflicting} date={storesQ.data.date} />
            <AttentionList title="⏱ Overdue" items={att.overdue} date={storesQ.data.date} />
            <AttentionList title="⚑ Restated after FINAL" items={att.restated} date={storesQ.data.date} />
          </aside>
        </div>
      ) : null}
      {storesQ.data ? (
        <>
          <h2>Stores on {storesQ.data.date}</h2>
          <DataTable
            caption="Stores"
            rows={stores}
            rowKey={(s) => s.store_id}
            columns={[
              { key: "s", header: "Store", render: (s) => <Link to={`/stores/${s.store_id}/${storesQ.data.date}`}>{s.store_id} {s.store_name}</Link> },
              { key: "r", header: "Region", render: (s) => s.region },
              { key: "st", header: "State", render: (s) => <><StatusBadge status={s.status} /> <FlagBadges overdue={s.overdue} underReview={s.under_review} override={s.is_override} /></> },
              { key: "t", header: "Tills", render: (s) => `${s.tills_reported}/${s.tills_expected}` },
              { key: "n", header: "Net", align: "right", render: (s) => <Money value={s.net_sales} paise={s.net_sales_paise} /> },
            ]}
          />
        </>
      ) : null}
    </section>
  );
}

function AttentionList({ title, items, date }: { title: string; items: StoreNode[]; date: string }) {
  return (
    <div className="attention">
      <h3>
        {title} ({items.length})
      </h3>
      {items.length === 0 ? (
        <p className="muted">None</p>
      ) : (
        <ul>
          {items.map((s) => (
            <li key={s.store_id}>
              <Link to={`/stores/${s.store_id}/${date}`}>
                {s.store_id} {s.store_name}
              </Link>
              {s.reasons.length ? ` ${s.reasons.join(", ")}` : ""}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
