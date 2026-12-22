import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { Kpi } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { useRange } from "../state/useRange";
import { formatDateTime, formatPct10 } from "../utils/format";

export function PipelineHealthPage() {
  const range = useRange();
  const q = useQuery({ queryKey: ["pipeline-health", range], queryFn: () => api.getPipelineHealth(range) });
  return (
    <section>
      <h1>Pipeline Health</h1>
      <QueryBoundary query={q}>
        {(d) => (
          <>
            <div className="tiles">
              <Kpi label="Run success rate" value={formatPct10(d.runs.success_pct10)} hint={`${d.runs.ok} of ${d.runs.n} runs`} tone={d.runs.failed ? "bad" : "good"} />
              <Kpi label="Files on time" value={formatPct10(d.arrivals.on_time_pct10)} hint={`${d.arrivals.late} late of ${d.arrivals.files}`} />
              <Kpi label="Replayed files" value={d.runs.files_replayed} hint="duplicates ignored" />
              <Kpi label="Rejected files" value={d.runs.files_rejected} />
            </div>
            <h2>Runs by mode</h2>
            <DataTable
              caption="Runs by mode"
              rows={d.runs.by_mode}
              rowKey={(r) => r.mode}
              columns={[
                { key: "m", header: "Mode", render: (r) => r.mode },
                { key: "n", header: "Runs", align: "right", render: (r) => r.n },
              ]}
            />
            <h2>Recent runs</h2>
            <DataTable
              caption="Recent pipeline runs"
              rows={d.recent_runs}
              rowKey={(r) => r.run_id}
              columns={[
                { key: "i", header: "Run", render: (r) => `#${r.run_id}` },
                { key: "m", header: "Mode", render: (r) => r.mode },
                { key: "s", header: "Status", render: (r) => (r.status === "SUCCEEDED" ? "✓ SUCCEEDED" : `✗ ${r.status}`) },
                { key: "t", header: "Started", render: (r) => formatDateTime(r.started_at) },
                { key: "p", header: "Published/quarantined", render: (r) => `${r.store_days_published}/${r.store_days_quarantined}` },
              ]}
            />
          </>
        )}
      </QueryBoundary>
    </section>
  );
}
