import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { ScoreBar } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { useRange } from "../state/useRange";
import { formatDateTime, formatPct10 } from "../utils/format";

export function RulesPage() {
  const range = useRange();
  const q = useQuery({ queryKey: ["q-rules", range], queryFn: () => api.getQualityRules(range) });
  return (
    <section>
      <h1>DQ Rules</h1>
      <p className="muted">Reconciliation rules R01-R08: a store-day that fails any rule is quarantined, never published.</p>
      <QueryBoundary query={q}>
        {(d) => (
          <DataTable
            caption="Reconciliation rules"
            rows={d.items}
            rowKey={(r) => r.rule}
            columns={[
              { key: "r", header: "Rule", render: (r) => `${r.rule} ${r.title}` },
              { key: "sv", header: "Severity", render: (r) => (r.severity === "HIGH" ? "✗ HIGH" : "⚠ MEDIUM") },
              { key: "e", header: "Evaluated", align: "right", render: (r) => r.evaluated },
              { key: "v", header: "Violations", align: "right", render: (r) => r.violations },
              { key: "p", header: "Pass rate", render: (r) => <ScoreBar tenths={r.pass_rate_pct10} text={formatPct10(r.pass_rate_pct10)} /> },
              { key: "l", header: "Last run", render: (r) => (r.last_run_id ? `#${r.last_run_id} ${formatDateTime(r.last_run_at)}` : "-") },
            ]}
          />
        )}
      </QueryBoundary>
    </section>
  );
}
