import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api";
import { DeltaChip, MetricCard, PageHead } from "../components/data/DataViz";
import { QueryBoundary } from "../components/states";
import { useRange } from "../state/useRange";
import { formatDateTime, formatPct10 } from "../utils/format";

/** Source catalogue: where data comes from and whether it is arriving on time. File outcomes live in Ingestion. */
export function SourcesPage() {
  const range = useRange();
  const q = useQuery({ queryKey: ["pipeline-health", range], queryFn: () => api.getPipelineHealth(range) });
  const sum = useQuery({ queryKey: ["ingest-summary", range], queryFn: () => api.getIngestionSummary(range) });
  return (
    <section>
      <PageHead title="Sources" lead="The systems we ingest from and whether each is delivering on time. For what happened to each file, open Ingestion." />
      <QueryBoundary query={q}>
        {(d) => (
          <>
            <div className="dv-panel">
              <div className="dv-section-title" style={{ marginTop: 0 }}>
                <h2>{d.source.name}</h2>
                <span className="chip chip-good">Connected</span>
              </div>
              <p className="muted" style={{ marginTop: 0 }}>
                Nightly till files (H/L/P/Z records) from 40 stores and 160 tills land in the incoming folder, are fingerprinted and loaded incrementally.
              </p>
              <div className="dv-grid kpis">
                <MetricCard
                  index={0}
                  label="On-time arrivals"
                  definition="Files first received by D+1 02:00 IST for their business date, as a share of all files received in the range."
                  value={formatPct10(d.arrivals.on_time_pct10)}
                  delta={sum.data ? <DeltaChip d={sum.data.kpis.late} kind="count" better="down" /> : undefined}
                  hint={`${d.arrivals.late} late of ${d.arrivals.files}`}
                  tone={d.arrivals.late ? "warn" : "good"}
                  to="/quality/ingestion"
                />
                <MetricCard index={1} label="Files in range" definition="Distinct till files received for business dates in the range." value={d.source.files} tone="info" to="/quality/ingestion" />
                <MetricCard
                  index={2}
                  label="Last file received"
                  definition="Timestamp of the most recent file delivered by this source, over all time."
                  value={<span style={{ fontSize: "var(--fs-lg)" }}>{formatDateTime(d.source.last_file_received_at)}</span>}
                />
                <MetricCard
                  index={3}
                  label="Data volume"
                  definition="Total size of the distinct files received in the range."
                  value={sum.data ? `${Math.trunc(sum.data.bytes / 1_000_000)}.${Math.trunc((sum.data.bytes % 1_000_000) / 100_000)} MB` : "-"}
                  hint="raw files kept for lineage"
                />
              </div>
              <p>
                <Link to="/quality/ingestion">Inspect files, duplicates and rejects</Link> · <Link to="/quality/health">See pipeline runs</Link>
              </p>
            </div>
          </>
        )}
      </QueryBoundary>
    </section>
  );
}
