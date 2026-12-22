import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { MetricCard, PageHead } from "../components/data/DataViz";
import { StateChip } from "../components/StatusBadge";
import { QueryBoundary } from "../components/states";
import { useRange } from "../state/useRange";
import type { Anomaly, AnomalyKind } from "../types/api";
import { formatDateTime } from "../utils/format";

const KINDS: AnomalyKind[] = ["FINANCIAL_MISMATCH", "DUPLICATE_CONFLICT", "TRUNCATED", "COUNT_MISMATCH", "REJECTED_FILE", "OVERDUE"];
const KIND_LABEL: Record<AnomalyKind, string> = {
  FINANCIAL_MISMATCH: "Financial mismatch",
  DUPLICATE_CONFLICT: "Duplicate conflict",
  TRUNCATED: "Truncated file",
  COUNT_MISMATCH: "Count mismatch",
  REJECTED_FILE: "Rejected file",
  OVERDUE: "Overdue till",
};
const SEV = { HIGH: "High", MEDIUM: "Medium", LOW: "Low" } as const;
function SevChip({ s }: { s: keyof typeof SEV }) {
  return <StateChip tone={s === "HIGH" ? "bad" : s === "MEDIUM" ? "warn" : "info"}>{SEV[s]}</StateChip>;
}

export function AnomaliesPage() {
  const range = useRange();
  const [status, setStatus] = useState<"" | "OPEN" | "RESOLVED">("");
  const [kind, setKind] = useState<"" | AnomalyKind>("");
  const [selected, setSelected] = useState<Anomaly | null>(null);
  const q = useQuery({
    queryKey: ["anomalies", range, status, kind],
    queryFn: () => api.getAnomalies({ ...range, status: status || undefined, kind: kind || undefined, limit: 100 }),
  });
  return (
    <section>
      <PageHead title="Anomalies" lead="Everything the pipeline could not prove: quarantined store-days, rejected files and overdue tills. Open one to see the evidence and release it." />
      <div className="toolbar">
        <label>
          Status
          <select value={status} onChange={(e) => setStatus(e.target.value as "" | "OPEN" | "RESOLVED")}>
            <option value="">All statuses</option>
            <option value="OPEN">Open</option>
            <option value="RESOLVED">Resolved</option>
          </select>
        </label>
        <label>
          Type
          <select value={kind} onChange={(e) => setKind(e.target.value as "" | AnomalyKind)}>
            <option value="">All types</option>
            {KINDS.map((k) => (
              <option key={k} value={k}>
                {KIND_LABEL[k]}
              </option>
            ))}
          </select>
        </label>
      </div>
      <QueryBoundary query={q}>
        {(d) => (
          <>
            <div className="dv-grid kpis">
              <MetricCard index={0} label="Total anomalies" definition="All issues detected in the range, open or resolved." value={d.counts.total} tone="info" />
              <MetricCard index={1} label="Critical (open)" definition="Open issues of high severity: financial mismatch or key conflict. They block publication of the store-day." value={d.counts.critical} tone={d.counts.critical ? "bad" : "good"} status={d.counts.critical ? { tone: "bad", text: "Needs review" } : { tone: "good", text: "None" }} to="/quarantine" />
              <MetricCard index={2} label="Open issues" definition="Issues not yet resolved or released." value={d.counts.open} tone={d.counts.open ? "warn" : "good"} />
            </div>
            <div className="split">
              <DataTable
                caption="Detected anomalies"
                rows={d.items}
                rowKey={(r) => r.id}
                empty="No anomalies in this range."
                columns={[
                  {
                    key: "i",
                    header: "ID",
                    render: (r) => (
                      <button type="button" className="link" onClick={() => setSelected(r)}>
                        {r.id}
                      </button>
                    ),
                  },
                  { key: "k", header: "Type", render: (r) => KIND_LABEL[r.kind] },
                  { key: "s", header: "Store-day", render: (r) => (r.store_id ? `${r.store_id} ${r.business_date ?? ""}` : "-") },
                  { key: "v", header: "Severity", render: (r) => <SevChip s={r.severity} /> },
                  { key: "st", header: "Status", render: (r) => (r.status === "OPEN" ? <StateChip tone="warn">Open</StateChip> : <StateChip tone="good">Resolved</StateChip>) },
                ]}
              />
              <aside className="side dv-inspector" aria-label="Anomaly detail">
                {selected ? (
                  <>
                    <h2>{selected.id}</h2>
                    <p>
                      <strong>{KIND_LABEL[selected.kind]}</strong> · <SevChip s={selected.severity} /> {selected.status === "OPEN" ? "Open" : "Resolved"}
                    </p>
                    <p>Reasons: <span className="ops-chips">{selected.reasons.map((r) => <span key={r} className="dv-code">{r}</span>)}</span></p>
                    <p>Detected {formatDateTime(selected.detected_at)}</p>
                    {selected.store_id && selected.business_date ? (
                      <p>
                        <Link to={`/stores/${selected.store_id}/${selected.business_date}`}>Open the store-day</Link>
                      </p>
                    ) : null}
                    {selected.case_id ? (
                      <p>
                        <Link to={`/quarantine/${selected.case_id}`}>Open the quarantine case (evidence and explanation)</Link>
                      </p>
                    ) : null}
                  </>
                ) : (
                  <p className="muted">Select an anomaly to see its details.</p>
                )}
              </aside>
            </div>
          </>
        )}
      </QueryBoundary>
    </section>
  );
}
