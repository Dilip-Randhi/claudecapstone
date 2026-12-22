import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { BarList, ChartCard, DV, MetricCard, PageHead, StackedBars, type SeriesDef } from "../components/data/DataViz";
import { QueryBoundary } from "../components/states";
import { StateChip } from "../components/StatusBadge";
import { useRange } from "../state/useRange";
import { formatDateTime, formatPct10 } from "../utils/format";

const RUN_SERIES: SeriesDef[] = [
  { key: "files_new", label: "New files", color: DV.s1 },
  { key: "files_replayed", label: "Replays ignored", color: DV.s2 },
  { key: "files_rejected", label: "Rejected", color: DV.s3 },
];

/** Pipeline: are the runs healthy, what did they process, what is alerting, what is being backfilled. */
export function PipelineHealthPage() {
  const range = useRange();
  const q = useQuery({ queryKey: ["pipeline-health", range], queryFn: () => api.getPipelineHealth(range) });
  const alerts = useQuery({ queryKey: ["alerts"], queryFn: () => api.listAlerts() });
  const backfills = useQuery({ queryKey: ["backfills"], queryFn: () => api.listBackfills() });
  return (
    <section>
      <PageHead
        title="Pipeline"
        lead="Are the runs healthy? What each run processed, what is alerting and what is being backfilled."
        actions={<Link to="/runs">Run history and backfill form</Link>}
      />
      <QueryBoundary query={q}>
        {(d) => {
          const runs = [...d.recent_runs].reverse().map((r) => ({ ...r, run: `#${r.run_id}` }));
          return (
            <>
              <div className="dv-grid kpis">
                <MetricCard
                  index={0}
                  label="Run success rate"
                  definition="Runs that finished SUCCEEDED / all runs. A failed run leaves the data as it was (every run is one transaction)."
                  value={formatPct10(d.runs.success_pct10)}
                  hint={`${d.runs.ok} of ${d.runs.n} runs`}
                  status={d.runs.failed ? { tone: "bad", text: `${d.runs.failed} failed` } : { tone: "good", text: "No failures" }}
                  tone={d.runs.failed ? "bad" : "good"}
                />
                <MetricCard
                  index={1}
                  label="Files on time"
                  definition="Files first received by D+1 02:00 IST as a share of all files received in the range."
                  value={formatPct10(d.arrivals.on_time_pct10)}
                  hint={`${d.arrivals.late} late of ${d.arrivals.files}`}
                  tone={d.arrivals.late ? "warn" : "good"}
                  to="/quality/ingestion"
                />
                <MetricCard index={2} label="Replays absorbed" definition="Files delivered again with identical content, recognised by hash and ignored across all runs." value={d.runs.files_replayed} hint="duplicates ignored" to="/quality/ingestion" />
                <MetricCard index={3} label="Files rejected" definition="Files refused for a file-level fault (F01-F09) across all runs." value={d.runs.files_rejected} tone={d.runs.files_rejected ? "warn" : "good"} to="/quality/ingestion" />
              </div>
              <div className="dv-grid main-side" style={{ gridTemplateColumns: "minmax(0, 1.6fr) minmax(0, 1fr)" }}>
                <ChartCard
                  title="Files handled per run"
                  subtitle="Latest runs, oldest to newest: new, replayed (ignored) and rejected files"
                  chart={<StackedBars data={runs} xKey="run" series={RUN_SERIES} />}
                  table={
                    <DataTable
                      caption="Files handled per run"
                      rows={runs}
                      rowKey={(r) => r.run_id}
                      columns={[
                        { key: "r", header: "Run", render: (r) => r.run },
                        { key: "n", header: "New", align: "right", render: (r) => r.files_new },
                        { key: "p", header: "Replayed", align: "right", render: (r) => r.files_replayed },
                        { key: "j", header: "Rejected", align: "right", render: (r) => r.files_rejected },
                      ]}
                    />
                  }
                />
                <div className="dv-panel">
                  <h3>Runs by mode</h3>
                  <BarList items={d.runs.by_mode.map((m) => ({ code: m.mode, label: m.n === 1 ? "run" : "runs", count: m.n }))} />
                </div>
              </div>
              <div className="dv-section-title">
                <h2>Recent runs</h2>
              </div>
              <DataTable
                caption="Recent pipeline runs"
                rows={d.recent_runs}
                rowKey={(r) => r.run_id}
                columns={[
                  { key: "i", header: "Run", render: (r) => `#${r.run_id}` },
                  { key: "m", header: "Mode", render: (r) => r.mode },
                  { key: "s", header: "Status", render: (r) => (r.status === "SUCCEEDED" ? <StateChip tone="good">SUCCEEDED</StateChip> : <StateChip tone="bad">{r.status}</StateChip>) },
                  { key: "t", header: "Started", render: (r) => formatDateTime(r.started_at) },
                  { key: "p", header: "Published/quarantined", render: (r) => `${r.store_days_published}/${r.store_days_quarantined}` },
                ]}
              />
            </>
          );
        }}
      </QueryBoundary>
      <div className="dv-grid cols-2">
        <div>
          <div className="dv-section-title">
            <h2>Alerts</h2>
            <Link to="/runs">All alerts</Link>
          </div>
          <QueryBoundary query={alerts} isEmpty={(d) => d.items.length === 0} emptyMessage="No alerts.">
            {(d) => (
              <DataTable
                caption="Latest alerts"
                rows={d.items.slice(0, 6)}
                rowKey={(a) => a.alert_id}
                columns={[
                  { key: "sev", header: "Severity", render: (a) => (a.severity === "HIGH" ? <StateChip tone="bad">High</StateChip> : a.severity === "WARN" ? <StateChip tone="warn" icon="warning">Warn</StateChip> : <StateChip tone="info">Info</StateChip>) },
                  { key: "c", header: "Code", render: (a) => <span className="dv-code">{a.code}</span> },
                  { key: "w", header: "Store-day", render: (a) => (a.store_id ? `${a.store_id} ${a.business_date ?? ""}` : "-") },
                ]}
              />
            )}
          </QueryBoundary>
        </div>
        <div>
          <div className="dv-section-title">
            <h2>Backfills</h2>
            <Link to="/runs">Start one</Link>
          </div>
          <QueryBoundary query={backfills} isEmpty={(d) => d.items.length === 0} emptyMessage="No backfills yet.">
            {(d) => (
              <DataTable
                caption="Latest backfills"
                rows={d.items.slice(0, 6)}
                rowKey={(b) => b.backfill_id}
                columns={[
                  { key: "id", header: "Backfill", render: (b) => `#${b.backfill_id}` },
                  { key: "r", header: "Range", render: (b) => `${b.from_date} → ${b.to_date}` },
                  { key: "s", header: "Status", render: (b) => (b.status === "DONE" ? <StateChip tone="good">Done</StateChip> : b.status === "FAILED" ? <StateChip tone="bad">Failed</StateChip> : <StateChip tone="warn">{b.status === "RUNNING" ? "Running" : "Pending"}</StateChip>) },
                ]}
              />
            )}
          </QueryBoundary>
        </div>
      </div>
    </section>
  );
}
