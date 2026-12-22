import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Kpi } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { useRange } from "../state/useRange";
import { formatDateTime, formatPct10 } from "../utils/format";

export function SourcesPage() {
  const range = useRange();
  const q = useQuery({ queryKey: ["pipeline-health", range], queryFn: () => api.getPipelineHealth(range) });
  return (
    <section>
      <h1>Data Sources</h1>
      <QueryBoundary query={q}>
        {(d) => (
          <>
            <h2>{d.source.name}</h2>
            <div className="tiles">
              <Kpi label="Status" value="✓ Connected" tone="good" hint="till files land in the incoming folder" />
              <Kpi label="Files in range" value={d.source.files} />
              <Kpi label="Last file received" value={formatDateTime(d.source.last_file_received_at)} />
              <Kpi label="On time" value={formatPct10(d.arrivals.on_time_pct10)} hint={`${d.arrivals.late} late of ${d.arrivals.files}`} />
              <Kpi label="Files seen / new / replayed / rejected" value={`${d.runs.files_seen} / ${d.runs.files_new} / ${d.runs.files_replayed} / ${d.runs.files_rejected}`} />
            </div>
          </>
        )}
      </QueryBoundary>
    </section>
  );
}
