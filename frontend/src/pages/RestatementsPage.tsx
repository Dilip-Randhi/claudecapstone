import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { PageHeader } from "../components/PageHeader";
import { StatusBadge } from "../components/StatusBadge";
import { ErrorState, LoadingState } from "../components/states";
import { Icon } from "../components/icons";
import { KpiCard, SegmentedControl } from "../components/viz";
import { useAppState } from "../state/appState";
import { useCarry } from "../state/useCarry";
import { useRange } from "../state/useRange";
import type { AsOfChange, FinanceAsOf } from "../types/finance";
import { formatDateTime } from "../utils/format";
import { RestatementsTable } from "./RestatementsTable";

type Sev = "ALL" | "HIGH";

export function RestatementsPage() {
  const range = useRange();
  const { dataset, setDataset } = useAppState();
  const [sp, setSp] = useSearchParams();
  const severity: Sev = sp.get("severity") === "HIGH" ? "HIGH" : "ALL";
  const q = { from: range.from, to: range.to, store: range.store, severity: severity === "HIGH" ? ("HIGH" as const) : undefined };
  const list = useQuery({ queryKey: ["finance", "restatements", q], queryFn: () => api.getFinanceRestatements(q), placeholderData: keepPreviousData });
  const stores = useQuery({ queryKey: ["stores", "filter"], queryFn: () => api.listStores() });
  const setSeverity = (v: Sev) =>
    setSp(
      (p) => {
        const n = new URLSearchParams(p);
        if (v === "HIGH") n.set("severity", "HIGH");
        else n.delete("severity");
        return n;
      },
      { replace: true },
    );

  return (
    <section className="restate">
      <PageHeader title="Restatements" sub="Published figures that changed after the fact, and what the report said at an earlier time." />
      {list.isPending ? <LoadingState label="Loading restatements" /> : null}
      {list.error && !list.data ? <ErrorState error={list.error} onRetry={() => void list.refetch()} /> : null}
      {list.data ? (
        <>
          <div className={`fin-kpis restate-kpis${list.isFetching ? " is-busy" : ""}`}>
            <KpiCard index={0} label="Restatements" value={String(list.data.summary.count)} meaning={`${list.data.summary.increases} raised a figure, ${list.data.summary.decreases} lowered one.`} info="Every time a published store-day figure was replaced by a new version (late file, resend completion, release or backfill) within the period selected above." />
            <KpiCard index={1} label="Net impact" value={list.data.summary.net_impact} tone={list.data.summary.net_impact_paise < 0 ? "bad" : undefined} meaning="New minus old net sales, summed." info="Sum of (new net sales - old net sales) across the restatements in scope. Negative means published sales went down." />
            <KpiCard index={2} label="FINAL days changed" value={String(list.data.summary.final_days_changed)} tone={list.data.summary.final_days_changed > 0 ? "warn" : undefined} meaning="Store-days that were already final when restated." info="Distinct store-days that had been closed as FINAL and were later corrected. These deserve a second look." />
            <KpiCard index={3} label="High severity" value={String(list.data.summary.high_count)} tone={list.data.summary.high_count > 0 ? "bad" : undefined} meaning="Restatements after a FINAL figure was published." info="Severity HIGH = the restated store-day had already been published as FINAL." />
          </div>
          <div className="stores-bar enter" role="group" aria-label="Restatement filters" style={{ ["--i" as string]: 4 }}>
            <SegmentedControl label="Severity" value={severity} onChange={setSeverity} options={[{ value: "ALL", label: "All severities" }, { value: "HIGH", label: "High only" }]} />
            <label>
              Store
              <select value={dataset} onChange={(e) => setDataset(e.target.value)}>
                <option value="">All stores</option>
                {(stores.data?.items ?? []).map((s) => (
                  <option key={s.store_id} value={s.store_id}>
                    {s.store_id} {s.store_name}
                  </option>
                ))}
              </select>
            </label>
            <span className="muted">
              Showing {list.data.items.length} of {list.data.summary.count} in {list.data.range.from} to {list.data.range.to}
            </span>
          </div>
          {list.data.items.length === 0 ? (
            <div className="state empty">
              <Icon name="empty" size={36} className="state-icon" />
              <span>No restatements match these filters.</span>
              {severity === "HIGH" ? (
                <button type="button" onClick={() => setSeverity("ALL")}>
                  Show all severities
                </button>
              ) : null}
            </div>
          ) : (
            <RestatementsTable rows={list.data.items} />
          )}
          <AsOf scope={{ from: range.from, to: range.to, store: range.store }} latest={list.data.items[0]?.at} />
        </>
      ) : null}
    </section>
  );
}

function minusMinute(iso: string): string {
  return new Date(Date.parse(iso) - 60_000).toISOString().slice(0, 16);
}

function AsOf({ scope, latest }: { scope: { from?: string; to?: string; store?: string }; latest: string | undefined }) {
  const [input, setInput] = useState("");
  const [asOf, setAsOf] = useState<string | undefined>(undefined);
  const q = useQuery({ queryKey: ["finance", "as-of", scope, asOf], queryFn: () => api.getFinanceAsOf({ ...scope, as_of: asOf as string }), enabled: asOf !== undefined, placeholderData: keepPreviousData });
  const submit = (v: string) => setAsOf(v ? `${v}:00Z` : undefined);
  return (
    <div className="asof enter">
      <h2>What did the report say then?</h2>
      <p className="muted">Pick a moment (UTC). We show the figures that were current at that time next to today&apos;s, for the period selected above.</p>
      <form
        className="stores-bar"
        onSubmit={(e) => {
          e.preventDefault();
          submit(input);
        }}
      >
        <label>
          Figures as they stood at (UTC)
          <input type="datetime-local" value={input} onChange={(e) => setInput(e.target.value)} />
        </label>
        <button type="submit" disabled={!input}>
          Show
        </button>
        {latest ? (
          <button
            type="button"
            className="btn-ghost"
            onClick={() => {
              const v = minusMinute(latest);
              setInput(v);
              submit(v);
            }}
          >
            Just before the latest restatement
          </button>
        ) : null}
      </form>
      {asOf === undefined ? <p className="muted">Nothing selected yet.</p> : null}
      {asOf !== undefined && q.isPending ? <LoadingState /> : null}
      {q.error && !q.data ? <ErrorState error={q.error} onRetry={() => void q.refetch()} /> : null}
      {q.data ? <AsOfResult d={q.data} busy={q.isFetching} /> : null}
    </div>
  );
}

function AsOfResult({ d, busy }: { d: FinanceAsOf; busy: boolean }) {
  const carry = useCarry();
  const rows: { label: string; then: string; now: string; diff: string; good: boolean | null }[] = [
    { label: "Net published (final + provisional)", then: d.then.net_published, now: d.now.net_published, diff: d.difference.net_published, good: d.difference.net_published_paise === 0 ? null : d.difference.net_published_paise > 0 },
    { label: "Final store-days", then: String(d.then.final_days), now: String(d.now.final_days), diff: signed(d.difference.final_days), good: null },
    { label: "Provisional store-days", then: String(d.then.provisional_days), now: String(d.now.provisional_days), diff: signed(d.difference.provisional_days), good: null },
    { label: "Held back store-days", then: String(d.then.held_back_days), now: String(d.now.held_back_days), diff: signed(d.difference.held_back_days), good: null },
  ];
  return (
    <div className={`asof-result${busy ? " is-busy" : ""}`} data-testid="as-of-result">
      <p>
        As of <strong>{formatDateTime(d.as_of)}</strong>: {d.changed_count} of {d.store_days} store-days differ from today.
      </p>
      <div className="table-wrap">
        <table className="table">
          <caption className="sr-only">As of {d.as_of} compared with now</caption>
          <thead>
            <tr>
              <th scope="col">Measure</th>
              <th scope="col" className="num">
                Then
              </th>
              <th scope="col" className="num">
                Now
              </th>
              <th scope="col" className="num">
                Change
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label}>
                <th scope="row">{r.label}</th>
                <td className="num">{r.then}</td>
                <td className="num">{r.now}</td>
                <td className="num">{r.diff}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {d.changed.length > 0 ? (
        <DataTable
          caption="Store-days that changed since then"
          rows={d.changed}
          rowKey={(r: AsOfChange) => `${r.store_id}-${r.business_date}`}
          columns={[
            { key: "s", header: "Store-day", render: (r) => <Link to={`/stores/${r.store_id}/${r.business_date}`} state={carry}>{r.store_id} {r.business_date}</Link> },
            { key: "a", header: "State then", render: (r) => <StatusBadge status={r.then_status} /> },
            { key: "b", header: "State now", render: (r) => <StatusBadge status={r.now_status} /> },
            { key: "tn", header: "Net then", align: "right", render: (r) => r.then_net },
            { key: "nn", header: "Net now", align: "right", render: (r) => r.now_net },
            { key: "d", header: "Change", align: "right", render: (r) => r.delta },
          ]}
        />
      ) : (
        <p className="muted">The figures for this period are the same now as they were then.</p>
      )}
    </div>
  );
}

const signed = (n: number): string => (n > 0 ? `+${n}` : String(n));
