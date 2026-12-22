import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { Kpi } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { Tabs } from "../components/Tabs";
import { useRange } from "../state/useRange";
import { formatDateTime, formatPct10 } from "../utils/format";

export function ProfilingPage() {
  const range = useRange();
  const q = useQuery({ queryKey: ["q-profile", range], queryFn: () => api.getQualityProfile(range) });
  const health = useQuery({ queryKey: ["pipeline-health", range], queryFn: () => api.getPipelineHealth(range) });
  return (
    <section>
      <h1>Profiling</h1>
      <QueryBoundary query={q}>
        {(d) => (
          <>
            <div className="tiles">
              <Kpi label="Raw records" value={d.rows.records} />
              <Kpi label="Avg completeness" value={formatPct10(d.completeness_pct10)} tone="good" />
              <Kpi label="Truncated files" value={`${d.files.truncated} (${formatPct10(d.files.truncated_pct10)})`} tone={d.files.truncated ? "warn" : "good"} />
              <Kpi label="Replay receipts" value={`${d.receipts.replays} (${formatPct10(d.receipts.replay_pct10)})`} hint="duplicate files ignored" />
              <Kpi label="Late files" value={`${d.files.late} (${formatPct10(d.files.late_pct10)})`} />
              <Kpi label="Rejected rows" value={d.rows.rejected_total} />
            </div>
            <Tabs
              label="Profiling sections"
              tabs={[
                {
                  id: "stat",
                  title: "Statistical Profile",
                  content: (
                    <DataTable
                      caption="Field statistics per till-day"
                      rows={d.fields}
                      rowKey={(f) => f.field}
                      columns={[
                        { key: "f", header: "Field", render: (f) => f.field },
                        { key: "c", header: "Till-days", align: "right", render: (f) => f.count },
                        { key: "mi", header: "Min", align: "right", render: (f) => f.min },
                        { key: "ma", header: "Max", align: "right", render: (f) => f.max },
                        { key: "me", header: "Mean", align: "right", render: (f) => f.mean },
                      ]}
                    />
                  ),
                },
                {
                  id: "desc",
                  title: "Data Description",
                  content: (
                    <dl className="totals">
                      <dt>Raw files kept</dt>
                      <dd>{d.raw_vs_published.raw_files}</dd>
                      <dt>Raw records kept</dt>
                      <dd>{d.raw_vs_published.raw_records}</dd>
                      <dt>Lines reported by the tills (Z trailers)</dt>
                      <dd>{d.raw_vs_published.till_reported_lines}</dd>
                      <dt>Lines in published (clean) store-days</dt>
                      <dd>{d.raw_vs_published.published_lines}</dd>
                      <dt>Published net sales (clean only)</dt>
                      <dd>{d.raw_vs_published.published_net}</dd>
                    </dl>
                  ),
                },
                {
                  id: "flags",
                  title: "Data Quality Flags",
                  content: (
                    <DataTable
                      caption="Rejected rows by error code"
                      rows={d.rows.rejected_by_code}
                      rowKey={(r) => r.code}
                      empty="No rejected rows in this range."
                      columns={[
                        { key: "c", header: "Error code", render: (r) => r.code },
                        { key: "n", header: "Rows", align: "right", render: (r) => r.n },
                      ]}
                    />
                  ),
                },
                {
                  id: "runs",
                  title: "Run History",
                  content: (
                    <QueryBoundary query={health}>
                      {(h) => (
                        <DataTable
                          caption="Recent pipeline runs"
                          rows={h.recent_runs}
                          rowKey={(r) => r.run_id}
                          columns={[
                            { key: "i", header: "Run", render: (r) => `#${r.run_id}` },
                            { key: "m", header: "Mode", render: (r) => r.mode },
                            { key: "s", header: "Status", render: (r) => (r.status === "SUCCEEDED" ? "✓ SUCCEEDED" : `✗ ${r.status}`) },
                            { key: "t", header: "Started", render: (r) => formatDateTime(r.started_at) },
                            { key: "f", header: "Files new/replay/rejected", render: (r) => `${r.files_new}/${r.files_replayed}/${r.files_rejected}` },
                          ]}
                        />
                      )}
                    </QueryBoundary>
                  ),
                },
              ]}
            />
          </>
        )}
      </QueryBoundary>
    </section>
  );
}
