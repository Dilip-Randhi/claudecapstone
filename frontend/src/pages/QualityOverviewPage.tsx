import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Kpi, ScoreBar, ScoreRing } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { TrendChart } from "../components/TrendChart";
import { useAppState } from "../state/appState";
import { useRange } from "../state/useRange";
import type { DimensionName } from "../types/api";
import { formatPct10 } from "../utils/format";

const DIMS: { key: DimensionName; label: string }[] = [
  { key: "complete", label: "Complete" },
  { key: "consistent", label: "Consistent" },
  { key: "valid", label: "Valid" },
  { key: "timely", label: "Timely" },
  { key: "unique", label: "Unique" },
  { key: "integrity", label: "Integrity" },
];

export function QualityOverviewPage() {
  const range = useRange();
  const { grain } = useAppState();
  const ov = useQuery({ queryKey: ["q-overview", range], queryFn: () => api.getQualityOverview(range) });
  const tr = useQuery({ queryKey: ["q-trends", range, grain], queryFn: () => api.getQualityTrends(range, grain) });
  return (
    <section>
      <h1>Data Quality Overview</h1>
      <QueryBoundary query={ov}>
        {(d) => (
          <>
            <p className="muted">
              {d.store_days.total} store-days · {d.raw_files} raw files · {d.raw_records} raw records · {d.range.from} to {d.range.to}
            </p>
            <div className="tiles">
              <div className="kpi">
                <ScoreRing tenths={d.health_score_pct10} label="Health score" />
                <div className="kpi-value">{formatPct10(d.health_score_pct10)}</div>
              </div>
              <Kpi label="Open anomalies" value={d.open_anomalies} tone={d.open_anomalies ? "bad" : "good"} />
              <Kpi label="Rule coverage" value={formatPct10(d.rule_coverage_pct10)} hint={`${d.active_rules} active rules`} />
              <Kpi label="Freshness" value={formatPct10(d.freshness_pct10)} hint="store-days not overdue" />
              <Kpi label="Critical issues" value={d.critical_issues} tone={d.critical_issues ? "bad" : "good"} hint="financial mismatch or conflict" />
              <Kpi label="Run success rate" value={formatPct10(d.run_success_pct10)} hint={`${d.runs_total} runs`} />
              <Kpi label="Excluded store-days" value={d.excluded_store_days} tone={d.excluded_store_days ? "warn" : "good"} hint="quarantined, not in finance totals" />
            </div>
            <h2>Quality dimensions</h2>
            <table className="table">
              <caption className="sr-only">Quality dimensions</caption>
              <tbody>
                {DIMS.map((m) => (
                  <tr key={m.key}>
                    <th scope="row">{m.label}</th>
                    <td>
                      <ScoreBar tenths={d.dimensions_pct10[m.key]} text={formatPct10(d.dimensions_pct10[m.key])} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </QueryBoundary>
      <h2>Rule pass rate and on-time arrivals</h2>
      <QueryBoundary query={tr}>
        {(d) => (
          <TrendChart
            caption={`Rule pass rate and on-time arrivals per ${d.grain}`}
            data={d.items}
            series={[
              { key: "rule_pass_rate_pct10", label: "Rule pass rate (tenths of %)", color: "#7c3aed" },
              { key: "on_time_pct10", label: "On-time files (tenths of %)", color: "#0ea5e9" },
            ]}
          />
        )}
      </QueryBoundary>
    </section>
  );
}
