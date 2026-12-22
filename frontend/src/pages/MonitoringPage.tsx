import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { ChartCard, DV, LinesOverTime, PageHead, StackedBars, type SeriesDef } from "../components/data/DataViz";
import { QueryBoundary } from "../components/states";
import { useAppState } from "../state/appState";
import { useRange } from "../state/useRange";
import type { TrendPoint } from "../types/api";
import { formatPct10 } from "../utils/format";

const OUTCOME: SeriesDef[] = [
  { key: "published", label: "Published", color: DV.s1 },
  { key: "quarantined", label: "Quarantined", color: DV.s2 },
];
const RATES: SeriesDef[] = [
  { key: "rule_pass_rate_pct10", label: "Rule pass rate", color: DV.s1 },
  { key: "on_time_pct10", label: "On-time files", color: DV.s2 },
];

function Table({ rows, cols, caption }: { rows: TrendPoint[]; cols: { key: keyof TrendPoint; label: string; pct?: boolean }[]; caption: string }) {
  return (
    <table className="table">
      <caption className="sr-only">{caption}</caption>
      <thead>
        <tr>
          <th>Period</th>
          {cols.map((c) => (
            <th key={c.key} className="num">
              {c.label}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.bucket}>
            <td>{r.bucket}</td>
            {cols.map((c) => (
              <td key={c.key} className="num">
                {c.pct ? formatPct10(Number(r[c.key])) : String(r[c.key])}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** Quality over time. Money trends live in Finance; file outcomes in Ingestion. */
export function MonitoringPage() {
  const range = useRange();
  const { grain } = useAppState();
  const q = useQuery({ queryKey: ["q-trends", range, grain], queryFn: () => api.getQualityTrends(range, grain) });
  return (
    <section>
      <PageHead title="Trends" lead={`Is quality improving or slipping? Grouped per ${grain}: change the grouping in the filter bar.`} />
      <QueryBoundary query={q} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <div className="dv-grid cols-2">
            <ChartCard
              title="Rule pass rate and on-time files"
              subtitle={`Per ${d.grain}, 0-100%. A falling line means more checks failing or files arriving late.`}
              chart={<LinesOverTime data={d.items} xKey="bucket" series={RATES} fmt={(v) => formatPct10(v)} domain={[0, 1000]} />}
              table={<Table rows={d.items} caption="Rule pass rate and on-time files" cols={[{ key: "rule_pass_rate_pct10", label: "Rule pass rate", pct: true }, { key: "on_time_pct10", label: "On-time files", pct: true }]} />}
            />
            <ChartCard
              title="Store-day outcomes"
              subtitle={`Published and quarantined store-days per ${d.grain}`}
              chart={<StackedBars data={d.items} xKey="bucket" series={OUTCOME} />}
              table={<Table rows={d.items} caption="Store-day outcomes" cols={[{ key: "published", label: "Published" }, { key: "quarantined", label: "Quarantined" }]} />}
            />
            <ChartCard
              title="Files and late files"
              subtitle={`Files received and how many arrived late, per ${d.grain}`}
              chart={<LinesOverTime data={d.items} xKey="bucket" series={[{ key: "files", label: "Files", color: DV.s1 }, { key: "late_files", label: "Late files", color: DV.s2 }]} />}
              table={<Table rows={d.items} caption="Files and late files" cols={[{ key: "files", label: "Files" }, { key: "late_files", label: "Late files" }]} />}
            />
          </div>
        )}
      </QueryBoundary>
    </section>
  );
}
