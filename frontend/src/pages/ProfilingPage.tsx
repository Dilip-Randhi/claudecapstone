import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { MetricCard, PageHead } from "../components/data/DataViz";
import { QueryBoundary } from "../components/states";
import { Tabs } from "../components/Tabs";
import { useRange } from "../state/useRange";
import { formatPct10 } from "../utils/format";

export function ProfilingPage() {
  const range = useRange();
  const q = useQuery({ queryKey: ["q-profile", range], queryFn: () => api.getQualityProfile(range) });
  return (
    <section>
      <PageHead title="Profiling" lead="What the data looks like: field statistics, raw versus published volumes and refused-row codes. File and delivery outcomes are in Ingestion." />
      <QueryBoundary query={q}>
        {(d) => (
          <>
            <div className="dv-grid kpis">
              <MetricCard index={0} label="Raw records" definition="Records (H, L, P and Z lines) read from the files in the range, before any filtering." value={d.rows.records} tone="info" />
              <MetricCard index={1} label="Completeness" definition="Average share of expected tills that delivered a file per store-day." value={formatPct10(d.completeness_pct10)} tone={d.completeness_pct10 >= 950 ? "good" : "warn"} to="/quality/sources" />
              <MetricCard index={2} label="Refused rows" definition="Records refused inside accepted files (row errors E01-E07). Details and examples are in Ingestion." value={d.rows.rejected_total} tone={d.rows.rejected_total ? "warn" : "good"} to="/quality/ingestion" />
              <MetricCard index={3} label="Lines reported vs published" definition="Lines declared by the tills' Z trailers against lines in published store-days; the gap is quarantined or awaiting data." value={`${d.raw_vs_published.published_lines} / ${d.raw_vs_published.till_reported_lines}`} hint="published / reported by tills" />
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
              ]}
            />
          </>
        )}
      </QueryBoundary>
    </section>
  );
}
