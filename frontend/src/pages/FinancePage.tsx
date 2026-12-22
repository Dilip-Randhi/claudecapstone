import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { ErrorState, LoadingState } from "../components/states";
import { Icon } from "../components/icons";
import { AreaTrend, BarList, ChartCard, ChartLegend, Donut, InfoTip, KpiCard, SegmentedControl, StackedBars, StateHeatmap, shortDate, type BarRow, type HeatRowData, type TrendSeries } from "../components/viz";
import { useCarry } from "../state/useCarry";
import { useRange } from "../state/useRange";
import type { StoreDayStatus } from "../types/api";
import type { FinanceDashboard, FinGrain, SeriesPoint } from "../types/finance";
import { compactPaise } from "../utils/format";

type Metric = "net" | "returns" | "txn" | "basket";
const METRICS: Record<Metric, { label: string; key: keyof SeriesPoint; text: keyof SeriesPoint | null; paise: boolean }> = {
  net: { label: "Net sales", key: "net_sales_paise", text: "net_sales", paise: true },
  returns: { label: "Returns", key: "returns_paise", text: "returns", paise: true },
  txn: { label: "Transactions", key: "txn_count", text: null, paise: false },
  basket: { label: "Average basket", key: "avg_basket_paise", text: "avg_basket", paise: true },
};
const count = (n: number) => n.toLocaleString("en-IN");
const TENDER = [
  { key: "cash", label: "Cash", color: "var(--series-1)" },
  { key: "card", label: "Card", color: "var(--series-2)" },
  { key: "upi", label: "UPI", color: "var(--series-3)" },
] as const;

const scrollTo = (id: string) => {
  const el = document.getElementById(id);
  const calm = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  el?.scrollIntoView?.({ behavior: calm ? "auto" : "smooth", block: "start" });
};
const rangeLabel = (a: string, b: string) => (a === b ? shortDate(a) : `${shortDate(a)} to ${shortDate(b)}`);

export function FinancePage() {
  const range = useRange();
  const [sp, setSp] = useSearchParams();
  const region = sp.get("region") ?? "";
  const storeFocus = sp.get("store") ?? "";
  const grain: FinGrain = sp.get("grain") === "week" ? "week" : "day";
  const store = storeFocus || range.store;
  const q = { from: range.from, to: range.to, store, region: region || undefined };
  const query = useQuery({ queryKey: ["finance", "dashboard", q, grain], queryFn: () => api.getFinanceDashboard(q, grain), placeholderData: keepPreviousData });
  const setParam = (k: string, v: string | null) =>
    setSp(
      (prev) => {
        const n = new URLSearchParams(prev);
        if (v) n.set(k, v);
        else n.delete(k);
        return n;
      },
      { replace: true },
    );

  return (
    <section className="fin">
      <PageHeader
        title="Overview"
        sub="Published, reconciled sales across stores for the period selected above."
        actions={query.data ? <PeriodBadge d={query.data} /> : null}
      />
      {region || storeFocus ? (
        <div className="focusbar enter" role="group" aria-label="Active filters">
          <span className="muted">Filtered to</span>
          {region ? (
            <button type="button" className="focus-chip" onClick={() => setParam("region", null)} aria-label={`Remove region filter ${region}`}>
              Region: {region} <Icon name="cross" size={12} />
            </button>
          ) : null}
          {storeFocus ? (
            <button type="button" className="focus-chip" onClick={() => setParam("store", null)} aria-label={`Remove store filter ${storeFocus}`}>
              Store: {storeFocus} <Icon name="cross" size={12} />
            </button>
          ) : null}
          {storeFocus ? <OpenStoreLink store={storeFocus} date={query.data?.range.to} /> : null}
        </div>
      ) : null}
      {query.isPending ? <LoadingState label="Loading overview" /> : null}
      {query.error && !query.data ? <ErrorState error={query.error} onRetry={() => void query.refetch()} /> : null}
      {query.data ? <Dashboard d={query.data} busy={query.isFetching} grain={grain} region={region} storeFocus={storeFocus} setParam={setParam} /> : null}
    </section>
  );
}

function PeriodBadge({ d }: { d: FinanceDashboard }) {
  return (
    <div className="period" title="Changes are compared with the preceding period of equal length">
      <Icon name="calendar" size={14} />
      <span>
        <strong>{rangeLabel(d.range.from, d.range.to)}</strong>
        <small>{d.previous.has_data ? `vs ${rangeLabel(d.previous.from, d.previous.to)}` : "no earlier period to compare"}</small>
      </span>
    </div>
  );
}

function OpenStoreLink({ store, date }: { store: string; date?: string }) {
  const carry = useCarry();
  if (!date) return null;
  return (
    <Link to={`/stores/${store}/${date}`} state={carry} className="focus-open">
      Open store-day {date} →
    </Link>
  );
}

function Dashboard({ d, busy, grain, region, storeFocus, setParam }: { d: FinanceDashboard; busy: boolean; grain: FinGrain; region: string; storeFocus: string; setParam: (k: string, v: string | null) => void }) {
  const nav = useNavigate();
  const carry = useCarry();
  const k = d.kpis;
  const note = d.previous.has_data ? `vs ${rangeLabel(d.previous.from, d.previous.to)}` : undefined;
  const empty = k.net_sales.value_paise === 0 && k.trust.total_days === 0;
  return (
    <>
      <Trust d={d} />
      {empty ? (
        <div className="state empty">
          <Icon name="empty" size={36} className="state-icon" />
          <span>No published store-days match these filters. Pick another period or clear a filter.</span>
        </div>
      ) : null}
      <div className={`fin-hero${busy ? " is-busy" : ""}`}>
        <KpiCard
          hero
          index={0}
          label="Net sales"
          value={k.net_sales.value}
          delta={k.net_sales}
          deltaNote={note}
          spark={k.net_sales.spark}
          meaning={`What stores sold after returns, across ${k.trust.final_days + k.trust.provisional_days} published store-days.`}
          info="Sales minus returns for the current published version of every PROVISIONAL or FINAL store-day in the period. Quarantined (held back) store-days are never included."
          onClick={() => scrollTo("fin-trend")}
        />
        <article className="kpi2 enter" style={{ ["--i" as string]: 1 }}>
          <div className="kpi2-main">
            <span className="kpi2-label">Collected</span>
            <span className="kpi2-value">{k.collected.total}</span>
            <span className="kpi2-meaning">Money received, split by how customers paid.</span>
            <div className="viz-share" role="img" aria-label={`Cash ${k.collected.cash_share.label}, Card ${k.collected.card_share.label}, UPI ${k.collected.upi_share.label}`}>
              {TENDER.map((t, i) => {
                const pct10 = k.collected[`${t.key}_share`].pct10 ?? 0;
                return pct10 > 0 ? <span key={t.key} style={{ flexGrow: pct10, background: t.color, animationDelay: `${i * 80}ms` }} /> : null;
              })}
            </div>
            <ul className="tender-list">
              {TENDER.map((t) => (
                <li key={t.key}>
                  <span className="viz-legend-key" style={{ background: t.color }} aria-hidden="true" />
                  <span className="tender-name">{t.label}</span>
                  <strong>{k.collected[t.key]}</strong>
                  <span className="muted">{k.collected[`${t.key}_share`].label}</span>
                </li>
              ))}
            </ul>
          </div>
          <InfoTip text="Cash + Card + UPI received on the published store-days of the period. It always equals net sales: the pipeline proves this on every store-day." label="Collected" />
        </article>
        <TrustCard d={d} onOpen={() => scrollTo("fin-heat")} />
      </div>
      <div className={`fin-kpis${busy ? " is-busy" : ""}`}>
        <KpiCard
          index={3}
          label="Gross sales"
          value={k.gross_sales.value}
          delta={k.gross_sales}
          deltaNote={note}
          spark={k.gross_sales.spark}
          meaning="Everything sold before returns."
          info="Sum of sales on published, reconciled store-days before returns are taken off."
        />
        <KpiCard
          index={4}
          label="Returns"
          value={k.returns.value}
          delta={k.returns}
          deltaNote={note}
          spark={k.returns.spark}
          sparkColor="var(--series-2)"
          meaning={k.returns.rate.label ? `${k.returns.rate.label} of gross sales came back as returns.` : "No sales to measure returns against."}
          info="Value of returned goods on published store-days. Return rate = returns / gross sales. A falling rate is good, so decreases are shown in green."
        />
        <KpiCard
          index={5}
          label="Transactions"
          value={count(k.transactions.value)}
          delta={k.transactions}
          deltaNote={note}
          spark={k.transactions.spark}
          meaning="Customer baskets rung up at the tills."
          info="Number of transactions on published, reconciled store-days."
        />
        <KpiCard
          index={6}
          label="Average basket"
          value={k.avg_basket.value}
          delta={k.avg_basket}
          deltaNote={note}
          spark={k.avg_basket.spark}
          meaning="Net sales per transaction."
          info="Net sales divided by transactions, rounded to the nearest paisa. Blank when there are no transactions."
        />
        <KpiCard
          index={7}
          label="Restatements"
          value={String(k.restatements.count)}
          delta={k.restatements}
          deltaNote={note}
          tone={k.restatements.high_count > 0 ? "warn" : undefined}
          meaning={`Net impact ${k.restatements.net_impact}; ${k.restatements.final_days_changed} FINAL store-days changed. Open the list.`}
          info="Published figures that were later corrected (late file, resend, release, backfill). Net impact is the sum of new minus old net sales; FINAL days changed counts store-days that were already final."
          to="/restatements"
        />
      </div>
      <div className="fin-grid">
        <TrendCard d={d} busy={busy} grain={grain} setParam={setParam} onDay={(day) => nav(`/stores?date=${day}`)} />
        <TenderCard d={d} busy={busy} />
        <RegionsCard d={d} busy={busy} region={region} setParam={setParam} />
        <RankingCard d={d} busy={busy} storeFocus={storeFocus} setParam={setParam} />
      </div>
      <HeatCard
        d={d}
        busy={busy}
        onOpen={(s, date) => nav(`/stores/${s}/${date}`, { state: carry })}
      />
    </>
  );
}

function Trust({ d }: { d: FinanceDashboard }) {
  const t = d.kpis.trust;
  const carry = useCarry();
  if (t.held_back_days === 0) return null;
  const held = d.heatmap.stores.flatMap((s) => s.cells.filter((c) => c.status === "QUARANTINED").map((c) => ({ store: s, date: c.date })));
  return (
    <div className="banner error trustbanner enter" role="note">
      <div className="trustbanner-body">
        <Icon name="quarantined" size={16} />
        <span>
          <strong>
            {t.held_back_days} store-day{t.held_back_days === 1 ? "" : "s"} held back
          </strong>{" "}
          (quarantined, not in these totals; {t.held_back} last published).
        </span>
        <span className="trustbanner-links">
          <Link to="/quarantine">Review quarantine</Link>
          <Link to="/quality/anomalies">See the issues</Link>
        </span>
        {held.length > 0 ? (
          <details className="trustbanner-list">
            <summary>Show store-days</summary>
            <ul className="held-list">
              {held.slice(0, 12).map((h) => (
                <li key={`${h.store.store_id}-${h.date}`}>
                  <Link to={`/stores/${h.store.store_id}/${h.date}`} state={carry}>
                    {h.store.store_id} {h.date}
                  </Link>{" "}
                  <span className="muted">{h.store.store_name}</span>
                </li>
              ))}
            </ul>
          </details>
        ) : null}
      </div>
    </div>
  );
}

function TrustCard({ d, onOpen }: { d: FinanceDashboard; onOpen: () => void }) {
  const t = d.kpis.trust;
  return (
    <article className="kpi2 trust enter" style={{ ["--i" as string]: 2 }}>
      <div className="kpi2-main">
        <span className="kpi2-label">Data trust</span>
        <div className="trust-body">
          <Donut
            ariaLabel={`Store-days: ${t.final_days} final, ${t.provisional_days} provisional, ${t.held_back_days} held back`}
            centerValue={t.final_share.label ?? "-"}
            centerLabel="final"
            onSelect={onOpen}
            segments={[
              { key: "final", label: "Final", value: t.final_days, text: `${t.final_days} store-days`, share: t.final_share.label, color: "var(--state-final)" },
              { key: "prov", label: "Provisional", value: t.provisional_days, text: `${t.provisional_days} store-days`, share: t.provisional_share.label, color: "var(--state-provisional)" },
              { key: "held", label: "Held back", value: t.held_back_days, text: `${t.held_back_days} store-days`, share: t.held_back_share.label, color: "var(--state-quarantined)" },
              { key: "wait", label: "Awaiting", value: t.awaiting_days, text: `${t.awaiting_days} store-days`, share: t.awaiting_share.label, color: "var(--state-awaiting)" },
            ]}
          />
          <ul className="trust-list">
            <li>
              <StatusBadge status="FINAL" /> <strong>{t.final_days}</strong>
            </li>
            <li>
              <StatusBadge status="PROVISIONAL" /> <strong>{t.provisional_days}</strong>
            </li>
            <li>
              <StatusBadge status="QUARANTINED" /> <strong>{t.held_back_days}</strong>
            </li>
            {t.awaiting_days > 0 ? (
              <li>
                <StatusBadge status="AWAITING" /> <strong>{t.awaiting_days}</strong>
              </li>
            ) : null}
          </ul>
        </div>
        <span className="kpi2-meaning">
          {t.total_days === 0 ? "No store-days in this period." : `${t.final_share.label} of ${t.total_days} store-days are final. ${t.held_back_days ? `${t.held_back} is held back.` : "Nothing is held back."}`}
        </span>
        <button type="button" className="link trust-link" onClick={onOpen}>
          See day by day
        </button>
      </div>
      <InfoTip text="Final = reconciled to every till's closing report and closed. Provisional = published but still open to late files. Held back = quarantined, excluded from totals. Value held back is the last figure published for those days." label="Data trust" />
    </article>
  );
}

function TrendCard({ d, busy, grain, setParam, onDay }: { d: FinanceDashboard; busy: boolean; grain: FinGrain; setParam: (k: string, v: string | null) => void; onDay: (day: string) => void }) {
  const [sp, setSp] = useSearchParams();
  const metric = (Object.keys(METRICS) as Metric[]).find((m) => m === sp.get("metric")) ?? "net";
  const M = METRICS[metric];
  const buckets = d.trend.map((t) => t.bucket);
  const series: TrendSeries[] = [
    {
      key: metric,
      label: M.label,
      color: "var(--series-1)",
      values: d.trend.map((t) => t[M.key] as number | null),
      texts: d.trend.map((t) => (M.text ? (t[M.text] as string | null) : count(t.txn_count))),
    },
  ];
  const yFormat = M.paise ? compactPaise : count;
  return (
    <div id="fin-trend" className="span-2">
      <ChartCard
        index={8}
        title={`${M.label} by ${grain === "day" ? "day" : "week"}`}
        subtitle="Hover to read a value. Click a day to see that day's stores."
        busy={busy}
        controls={
          <>
            <SegmentedControl
              label="Measure"
              value={metric}
              onChange={(v) =>
                setSp(
                  (p) => {
                    const n = new URLSearchParams(p);
                    n.set("metric", v);
                    return n;
                  },
                  { replace: true },
                )
              }
              options={(Object.keys(METRICS) as Metric[]).map((m) => ({ value: m, label: METRICS[m].label }))}
            />
            <SegmentedControl label="Grain" value={grain} onChange={(v) => setParam("grain", v === "day" ? null : v)} options={[{ value: "day", label: "Day" }, { value: "week", label: "Week" }]} />
          </>
        }
        chart={<AreaTrend buckets={buckets} series={series} yFormat={yFormat} ariaLabel={`${M.label} by ${grain}`} onPick={grain === "day" ? (i) => onDay(buckets[i] ?? "") : undefined} />}
        table={
          <DataTable
            caption={`${M.label} by ${grain}`}
            rows={d.trend}
            rowKey={(r) => r.bucket}
            columns={[
              { key: "b", header: grain === "day" ? "Day" : "Week of", render: (r) => r.bucket },
              { key: "n", header: "Net sales", align: "right", render: (r) => r.net_sales },
              { key: "g", header: "Gross sales", align: "right", render: (r) => r.sales },
              { key: "r", header: "Returns", align: "right", render: (r) => r.returns },
              { key: "t", header: "Transactions", align: "right", render: (r) => count(r.txn_count) },
              { key: "a", header: "Average basket", align: "right", render: (r) => r.avg_basket ?? "-" },
            ]}
          />
        }
      />
    </div>
  );
}

function TenderCard({ d, busy }: { d: FinanceDashboard; busy: boolean }) {
  const [hidden, setHidden] = useHidden();
  const all: TrendSeries[] = TENDER.map((t) => ({
    key: t.key,
    label: t.label,
    color: t.color,
    values: d.trend.map((p) => p[`${t.key}_paise`]),
    texts: d.trend.map((p) => p[t.key]),
  }));
  const shown = all.filter((s) => !hidden.has(s.key));
  return (
    <ChartCard
      index={9}
      title="Collected by payment type"
      subtitle="Cash, card and UPI over time. Click a legend item to hide it."
      busy={busy}
      legend={<ChartLegend items={TENDER.map((t) => ({ key: t.key, label: t.label, color: t.color }))} hidden={hidden} onToggle={setHidden} label="Payment types" />}
      chart={<StackedBars buckets={d.trend.map((p) => p.bucket)} series={shown} totals={hidden.size === 0 ? d.trend.map((p) => p.net_sales) : undefined} yFormat={compactPaise} ariaLabel="Collected by payment type" />}
      table={
        <DataTable
          caption="Collected by payment type"
          rows={d.trend}
          rowKey={(r) => r.bucket}
          columns={[
            { key: "b", header: "Period", render: (r) => r.bucket },
            { key: "c", header: "Cash", align: "right", render: (r) => r.cash },
            { key: "d", header: "Card", align: "right", render: (r) => r.card },
            { key: "u", header: "UPI", align: "right", render: (r) => r.upi },
            { key: "t", header: "Collected", align: "right", render: (r) => r.net_sales },
          ]}
        />
      }
    />
  );
}

function useHidden(): [Set<string>, (k: string) => void] {
  const [hidden, set] = useState<Set<string>>(new Set());
  return [
    hidden,
    (k: string) =>
      set((prev) => {
        const n = new Set(prev);
        if (n.has(k)) n.delete(k);
        else if (n.size < TENDER.length - 1) n.add(k);
        return n;
      }),
  ];
}

function RegionsCard({ d, busy, region, setParam }: { d: FinanceDashboard; busy: boolean; region: string; setParam: (k: string, v: string | null) => void }) {
  const rows: BarRow[] = d.regions.map((r) => ({
    key: r.region,
    label: r.region,
    sub: `${r.stores} store${r.stores === 1 ? "" : "s"} · ${r.share.label ?? "-"} of net sales`,
    value: r.net_sales_paise,
    valueText: r.net_sales,
    delta: r,
    tooltip: [
      { label: "Net sales", value: r.net_sales },
      { label: "Share", value: r.share.label ?? "-" },
      { label: "Average basket", value: r.avg_basket ?? "-" },
      { label: "Transactions", value: count(r.txn_count) },
      { label: "Change vs previous", value: r.delta_label ?? "n/a" },
    ],
  }));
  return (
    <ChartCard
      index={10}
      title="Regions"
      subtitle="Click a region to filter this whole page."
      busy={busy}
      chart={<BarList ariaLabel="Net sales by region" rows={rows} activeKey={region || null} onSelect={(k) => setParam("region", region === k ? null : k)} />}
      table={
        <DataTable
          caption="Net sales by region"
          rows={d.regions}
          rowKey={(r) => r.region}
          columns={[
            { key: "r", header: "Region", render: (r) => r.region },
            { key: "s", header: "Stores", align: "right", render: (r) => r.stores },
            { key: "n", header: "Net sales", align: "right", render: (r) => r.net_sales },
            { key: "p", header: "Share", align: "right", render: (r) => r.share.label ?? "-" },
            { key: "b", header: "Average basket", align: "right", render: (r) => r.avg_basket ?? "-" },
            { key: "c", header: "Change", align: "right", render: (r) => r.delta_label ?? "-" },
          ]}
        />
      }
    />
  );
}

function RankingCard({ d, busy, storeFocus, setParam }: { d: FinanceDashboard; busy: boolean; storeFocus: string; setParam: (k: string, v: string | null) => void }) {
  const [side, setSide] = useState<"top" | "bottom">("top");
  const list = side === "top" ? d.ranking.slice(0, 10) : d.ranking.slice(-10).reverse();
  const rows: BarRow[] = list.map((r) => ({
    key: r.store_id,
    label: r.store_name,
    sub: `${r.store_id} · ${r.region}`,
    value: r.net_sales_paise,
    valueText: r.net_sales,
    delta: r,
    tooltip: [
      { label: "Net sales", value: r.net_sales },
      { label: "Share", value: r.share.label ?? "-" },
      { label: "Average basket", value: r.avg_basket ?? "-" },
      { label: "Final store-days", value: `${r.final_days} of ${r.store_days}` },
      { label: "Change vs previous", value: r.delta_label ?? "n/a" },
    ],
  }));
  return (
    <ChartCard
      className="span-2"
      index={11}
      title="Store ranking"
      subtitle="Net sales per store. Click a store to focus the page on it."
      busy={busy}
      controls={<SegmentedControl label="Ranking" value={side} onChange={setSide} options={[{ value: "top", label: "Top 10" }, { value: "bottom", label: "Bottom 10" }]} />}
      chart={<BarList ariaLabel={`${side === "top" ? "Top" : "Bottom"} stores by net sales`} rows={rows} activeKey={storeFocus || null} onSelect={(k) => setParam("store", storeFocus === k ? null : k)} />}
      table={
        <DataTable
          caption="Stores by net sales"
          rows={d.ranking}
          rowKey={(r) => r.store_id}
          columns={[
            { key: "s", header: "Store", render: (r) => `${r.store_id} ${r.store_name}` },
            { key: "g", header: "Region", render: (r) => r.region },
            { key: "n", header: "Net sales", align: "right", render: (r) => r.net_sales },
            { key: "p", header: "Share", align: "right", render: (r) => r.share.label ?? "-" },
            { key: "b", header: "Average basket", align: "right", render: (r) => r.avg_basket ?? "-" },
            { key: "c", header: "Change", align: "right", render: (r) => r.delta_label ?? "-" },
          ]}
        />
      }
    />
  );
}

function HeatCard({ d, busy, onOpen }: { d: FinanceDashboard; busy: boolean; onOpen: (store: string, date: string) => void }) {
  const rows: HeatRowData[] = d.heatmap.stores.map((s) => ({
    id: s.store_id,
    label: s.store_name,
    sub: `${s.store_id} · ${s.region}`,
    cells: s.cells.map((c) => ({ date: c.date, status: c.status, flag: c.under_review, text: c.net_sales ? `${c.net_sales}${c.status === "QUARANTINED" ? " (held back)" : ""}` : null })),
  }));
  const order: StoreDayStatus[] = ["FINAL", "PROVISIONAL", "QUARANTINED", "AWAITING"];
  return (
    <div id="fin-heat">
      <ChartCard
        index={12}
        title="Store-days by state"
        subtitle="Every store on every day: is the figure trusted? Click a cell to open that store-day."
        busy={busy}
        legend={
          <ul className="legend heat-legend" aria-label="States">
            {order.map((s) => (
              <li key={s}>
                <StatusBadge status={s} />
              </li>
            ))}
          </ul>
        }
        chart={<StateHeatmap ariaLabel="Reconciliation state by store and day" dates={d.heatmap.dates} rows={rows} onSelect={onOpen} />}
        table={
          <DataTable
            caption="Store-day states"
            rows={d.heatmap.stores.flatMap((s) => s.cells.map((c) => ({ ...c, store: s })))}
            rowKey={(r) => `${r.store.store_id}-${r.date}`}
            columns={[
              { key: "s", header: "Store", render: (r) => `${r.store.store_id} ${r.store.store_name}` },
              { key: "d", header: "Day", render: (r) => r.date },
              { key: "st", header: "State", render: (r) => <StatusBadge status={r.status} /> },
              { key: "n", header: "Net sales", align: "right", render: (r) => r.net_sales ?? "-" },
            ]}
          />
        }
      />
    </div>
  );
}
