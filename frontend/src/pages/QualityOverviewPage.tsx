import { useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../api";
import { ChartCard, DV, DeltaChip, Info, LinesOverTime, MetricCard, PageHead } from "../components/data/DataViz";
import { ScoreRing } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { StateChip } from "../components/StatusBadge";
import { useRange } from "../state/useRange";
import type { DimensionName } from "../types/api";
import { formatDateTime, formatPct10 } from "../utils/format";

const DIMS: Record<DimensionName, { label: string; def: string; to: string }> = {
  complete: { label: "Complete", def: "Tills that sent a file / tills expected, for store-days with any data.", to: "/quality/sources" },
  consistent: { label: "Consistent", def: "Passes of rules R02-R06 (till totals agree with their own lines and tenders).", to: "/quality/rules" },
  valid: { label: "Valid", def: "Records accepted / records received; the rest are row errors E01-E07.", to: "/quality/ingestion" },
  timely: { label: "Timely", def: "Store-days not overdue past their cut-off.", to: "/quality/sources" },
  unique: { label: "Unique", def: "Store-days without an open key conflict (same key, different content).", to: "/quality/anomalies" },
  integrity: { label: "Integrity", def: "Passes of rules R01, R07 and R08 (trailer present, transactions balance, no open conflicts).", to: "/quality/rules" },
};
const tone = (t: number) => (t >= 950 ? "good" : t >= 800 ? "warn" : "bad");

function TraceFigure() {
  const nav = useNavigate();
  const stores = useQuery({ queryKey: ["stores", "filter"], queryFn: () => api.listStores() });
  const dates = useQuery({ queryKey: ["dates"], queryFn: () => api.getDates() });
  const [store, setStore] = useState("");
  const [date, setDate] = useState("");
  const list = dates.data?.dates ?? [];
  const s = store || stores.data?.items[0]?.store_id || "";
  const d = date || dates.data?.max || "";
  function go(e: FormEvent) {
    e.preventDefault();
    if (s && d) nav(`/lineage/${s}/${d}`);
  }
  return (
    <form className="dv-panel" onSubmit={go} aria-label="Trace a figure">
      <h3>Trace a figure</h3>
      <p className="muted" style={{ marginTop: 0 }}>
        Pick a store and a day to follow its published net sales back to the files and lines behind it.
      </p>
      <div className="dv-trace">
        <label>
          Store
          <select value={s} onChange={(e) => setStore(e.target.value)}>
            {(stores.data?.items ?? []).map((x) => (
              <option key={x.store_id} value={x.store_id}>
                {x.store_id} {x.store_name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Business date
          <select value={d} onChange={(e) => setDate(e.target.value)}>
            {list.map((x) => (
              <option key={x.date} value={x.date}>
                {x.date}
              </option>
            ))}
          </select>
        </label>
        <button type="submit" disabled={!s || !d}>
          Trace lineage
        </button>
      </div>
    </form>
  );
}

export function QualityOverviewPage() {
  const range = useRange();
  const sum = useQuery({ queryKey: ["q-summary", range], queryFn: () => api.getQualitySummary(range) });
  const ov = useQuery({ queryKey: ["q-overview", range], queryFn: () => api.getQualityOverview(range) });
  return (
    <section>
      <PageHead
        title="Data health"
        lead="Is the data we publish trustworthy right now? One screen: score, open issues, rule results, freshness and the last run. Each card opens the page that explains it."
      />
      <QueryBoundary query={sum}>
        {(d) => {
          const sev = d.open_anomalies.by_severity;
          const run = d.last_run;
          return (
            <>
              <div className="dv-hero">
                <div className="dv-score">
                  <ScoreRing tenths={d.health.value} label="Health score" />
                  <div className="dv-score-value">{formatPct10(d.health.value)}</div>
                  <DeltaChip d={d.health} kind="rate" better="up" />
                  <small className="muted" style={{ textAlign: "center" }}>
                    Average of six dimensions <Info text="Complete, Consistent, Valid, Timely, Unique and Integrity, each 0-100%, averaged with equal weight (ADR-015)." />
                  </small>
                </div>
                <div className="dv-grid kpis" style={{ margin: 0 }}>
                  <MetricCard
                    index={0}
                    label="Open anomalies"
                    definition="Quarantine cases still open plus unacknowledged overdue alerts in the range. High = financial mismatch or conflict."
                    value={d.open_anomalies.value}
                    delta={<DeltaChip d={d.open_anomalies} kind="count" better="down" />}
                    status={sev.HIGH ? { tone: "bad", text: `${sev.HIGH} high` } : { tone: "good", text: "No high severity" }}
                    hint={`${sev.MEDIUM} medium, ${sev.LOW} low`}
                    tone={sev.HIGH ? "bad" : d.open_anomalies.value ? "warn" : "good"}
                    to="/quality/anomalies"
                  />
                  <MetricCard
                    index={1}
                    label="Rule pass rate"
                    definition="Share of reconciliation checks (rules R01-R08 over every till-day) that passed on their latest evaluation."
                    value={formatPct10(d.rule_pass.value)}
                    delta={<DeltaChip d={d.rule_pass} kind="rate" better="up" />}
                    hint={`${d.rules.filter((r) => r.violations > 0).length} of ${d.rules.length} rules with violations`}
                    spark={d.rule_pass_daily.map((x) => x.pass_rate_pct10)}
                    sparkLabel="Daily rule pass rate"
                    tone={tone(d.rule_pass.value)}
                    to="/quality/rules"
                  />
                  <MetricCard
                    index={2}
                    label="Freshness"
                    definition="Store-days that are not overdue: every expected till file arrived before the cut-off (D+1 02:00 IST)."
                    value={formatPct10(d.freshness.value)}
                    delta={<DeltaChip d={d.freshness} kind="rate" better="up" />}
                    hint={d.last_file_received_at ? `last file ${formatDateTime(d.last_file_received_at)}` : "no files yet"}
                    tone={tone(d.freshness.value)}
                    to="/quality/sources"
                  />
                  <MetricCard
                    index={3}
                    label="Last pipeline run"
                    definition="The most recent pipeline run: its mode, outcome and how many store-days it published or quarantined."
                    value={run ? `#${run.run_id}` : "-"}
                    status={run ? { tone: run.status === "SUCCEEDED" ? "good" : run.status === "FAILED" ? "bad" : "warn", text: run.status.toLowerCase() } : undefined}
                    hint={run ? `${run.mode} · ${formatDateTime(run.started_at)} · published ${run.store_days_published}, quarantined ${run.store_days_quarantined}` : "no runs yet"}
                    to="/quality/health"
                  />
                </div>
              </div>

              <div className="dv-grid main-side" style={{ gridTemplateColumns: "minmax(0, 1.3fr) minmax(0, 1fr)" }}>
                <div className="dv-panel">
                  <h3>Quality dimensions</h3>
                  <table className="table">
                    <caption className="sr-only">Quality dimensions</caption>
                    <tbody>
                      {d.dimensions.map((x) => (
                        <tr key={x.key}>
                          <th scope="row">
                            <Link to={DIMS[x.key].to}>{DIMS[x.key].label}</Link>
                          </th>
                          <td style={{ width: "40%" }}>
                            <span className="dv-dim-bar" style={{ display: "block" }}>
                              <span className={`dv-dim-fill ${tone(x.value)}`} style={{ width: `${Math.min(100, x.value / 10)}%` }} />
                            </span>
                          </td>
                          <td className="num">
                            <Info text={DIMS[x.key].def} /> <strong>{formatPct10(x.value)}</strong> <DeltaChip d={x} kind="rate" better="up" />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div className="dv-panel">
                  <h3>Rules needing attention</h3>
                  {d.rules.some((r) => r.violations > 0) ? (
                    <ul className="dv-attn">
                      {d.rules
                        .filter((r) => r.violations > 0)
                        .sort((a, b) => b.violations - a.violations)
                        .map((r) => (
                          <li key={r.rule}>
                            <Link to="/quality/rules">
                              <span>
                                <strong>
                                  {r.rule} {r.title}
                                </strong>
                                <small>
                                  {r.violations} of {r.evaluated} checks failed · {formatPct10(r.pass_rate_pct10)} pass
                                </small>
                              </span>
                              <StateChip tone={r.severity === "HIGH" ? "bad" : "warn"}>{r.severity === "HIGH" ? "High" : "Medium"}</StateChip>
                            </Link>
                          </li>
                        ))}
                    </ul>
                  ) : (
                    <p className="dv-ok">All {d.rules.length} reconciliation rules pass in this range.</p>
                  )}
                  {ov.data ? (
                    <p className="muted" style={{ marginBottom: 0 }}>
                      {ov.data.store_days.total} store-days · {ov.data.raw_files} files · {ov.data.raw_records} records · {ov.data.excluded_store_days} quarantined (not in finance totals)
                    </p>
                  ) : null}
                </div>
              </div>

              <div className="dv-grid cols-2">
                <ChartCard
                  title="Rule pass rate by day"
                  subtitle="Share of checks passing on each business day"
                  chart={<LinesOverTime data={d.rule_pass_daily} xKey="date" series={[{ key: "pass_rate_pct10", label: "Rule pass rate", color: DV.s1 }]} fmt={(v) => formatPct10(v)} domain={[0, 1000]} />}
                  table={
                    <table className="table">
                      <caption className="sr-only">Rule pass rate by day</caption>
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th className="num">Pass rate</th>
                        </tr>
                      </thead>
                      <tbody>
                        {d.rule_pass_daily.map((r) => (
                          <tr key={r.date}>
                            <td>{r.date}</td>
                            <td className="num">{formatPct10(r.pass_rate_pct10)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  }
                />
                <TraceFigure />
              </div>
            </>
          );
        }}
      </QueryBoundary>
    </section>
  );
}
