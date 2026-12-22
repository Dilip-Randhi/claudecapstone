import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { Heatmap, Info, MetricCard, PageHead } from "../components/data/DataViz";
import { ScoreBar } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { StateChip } from "../components/StatusBadge";
import { useAppState } from "../state/appState";
import { useRange } from "../state/useRange";
import type { MatrixBy } from "../types/ingestion";
import { formatDateTime, formatPct10 } from "../utils/format";

function RuleMatrix({ by }: { by: MatrixBy }) {
  const range = useRange();
  const { setDataset } = useAppState();
  const q = useQuery({ queryKey: ["rule-matrix", range, by], queryFn: () => api.getRuleMatrix(range, by) });
  return (
    <QueryBoundary query={q} isEmpty={(d) => d.items.length === 0} emptyMessage="No rule results in this range.">
      {(d) => (
        <Heatmap
          rows={d.items.map((i) => ({ key: i.key, label: i.label }))}
          cols={d.rules.map((r) => ({ key: r.rule, label: r.rule, title: `${r.rule} ${r.title}` }))}
          cell={(row, col) => d.items.find((i) => i.key === row)?.cells[col]}
          onRow={by === "store" ? (key) => setDataset(key) : undefined}
        />
      )}
    </QueryBoundary>
  );
}

export function RulesPage() {
  const range = useRange();
  const [by, setBy] = useState<MatrixBy>("day");
  const q = useQuery({ queryKey: ["q-rules", range], queryFn: () => api.getQualityRules(range) });
  return (
    <section>
      <PageHead
        title="Rules"
        lead="The eight reconciliation rules (R01-R08). A store-day that fails any rule is quarantined, never published. See which rule fails, when and where."
      />
      <QueryBoundary query={q}>
        {(d) => {
          const failing = d.items.filter((r) => r.violations > 0);
          const total = d.items.reduce((a, r) => a + r.violations, 0);
          return (
            <>
              <div className="dv-grid kpis">
                <MetricCard index={0} label="Rules evaluated" definition="Reconciliation rules with at least one check in the range." value={d.items.filter((r) => r.evaluated > 0).length} hint={`of ${d.items.length} rules`} tone="info" />
                <MetricCard
                  index={1}
                  label="Rules with violations"
                  definition="Rules that failed at least one till-day on their latest evaluation."
                  value={failing.length}
                  status={failing.length ? { tone: "warn", text: `${total} failed checks` } : { tone: "good", text: "All passing" }}
                  tone={failing.length ? "warn" : "good"}
                />
                <MetricCard
                  index={2}
                  label="Highest-severity failure"
                  definition="High-severity rules (R02, R05, R06, R07, R08) block publication on failure; medium rules hold back the day until proven."
                  value={failing.find((r) => r.severity === "HIGH")?.rule ?? "None"}
                  hint={failing.find((r) => r.severity === "HIGH")?.title ?? "no high-severity failures"}
                  tone={failing.some((r) => r.severity === "HIGH") ? "bad" : "good"}
                  to="/quality/anomalies"
                />
              </div>
              <DataTable
                caption="Reconciliation rules"
                rows={d.items}
                rowKey={(r) => r.rule}
                columns={[
                  { key: "r", header: "Rule", render: (r) => `${r.rule} ${r.title}` },
                  { key: "sv", header: "Severity", render: (r) => (r.severity === "HIGH" ? <StateChip tone="bad">High</StateChip> : <StateChip tone="warn">Medium</StateChip>) },
                  { key: "e", header: "Evaluated", align: "right", render: (r) => r.evaluated },
                  { key: "v", header: "Violations", align: "right", render: (r) => r.violations },
                  { key: "p", header: "Pass rate", render: (r) => <ScoreBar tenths={r.pass_rate_pct10} text={formatPct10(r.pass_rate_pct10)} /> },
                  { key: "l", header: "Last run", render: (r) => (r.last_run_id ? <Link to="/runs">{`#${r.last_run_id}`}</Link> : "-"), align: "right" },
                ]}
              />
              <p className="muted">
                Last evaluated {formatDateTime(d.items.find((r) => r.last_run_at)?.last_run_at)}. Pass rate = passed checks / evaluated checks <Info text="A check is one rule on one till-day. Only the latest result per check counts." />
              </p>
            </>
          );
        }}
      </QueryBoundary>
      <div className="dv-section-title">
        <h2>Where the rules fail</h2>
        <div className="dv-toggle" role="group" aria-label="Matrix rows">
          {(["day", "store"] as const).map((v) => (
            <button key={v} type="button" className={by === v ? "is-on" : ""} aria-pressed={by === v} onClick={() => setBy(v)}>
              By {v}
            </button>
          ))}
        </div>
      </div>
      <div className="dv-panel">
        <p className="muted" style={{ marginTop: 0 }}>
          Each cell counts failed checks for one rule {by === "day" ? "on one business day" : "at one store"}. Hover a cell for detail{by === "store" ? "; click a store to filter every page to it" : ""}.
        </p>
        <RuleMatrix by={by} />
      </div>
    </section>
  );
}
