import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { Kpi } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { useRange } from "../state/useRange";
import type { Anomaly, AnomalyKind } from "../types/api";
import { formatDateTime } from "../utils/format";

const KINDS: AnomalyKind[] = ["FINANCIAL_MISMATCH", "DUPLICATE_CONFLICT", "TRUNCATED", "COUNT_MISMATCH", "REJECTED_FILE", "OVERDUE"];
const SEV = { HIGH: "✗ High", MEDIUM: "⚠ Medium", LOW: "ℹ Low" } as const;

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
      <h1>Anomalies</h1>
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
                {k}
              </option>
            ))}
          </select>
        </label>
      </div>
      <QueryBoundary query={q}>
        {(d) => (
          <>
            <div className="tiles">
              <Kpi label="Total anomalies" value={d.counts.total} />
              <Kpi label="Critical (open)" value={d.counts.critical} tone={d.counts.critical ? "bad" : "good"} />
              <Kpi label="Open issues" value={d.counts.open} tone={d.counts.open ? "warn" : "good"} />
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
                  { key: "k", header: "Type", render: (r) => r.kind },
                  { key: "s", header: "Store-day", render: (r) => (r.store_id ? `${r.store_id} ${r.business_date ?? ""}` : "-") },
                  { key: "v", header: "Severity", render: (r) => SEV[r.severity] },
                  { key: "st", header: "Status", render: (r) => (r.status === "OPEN" ? "⚠ Open" : "✓ Resolved") },
                ]}
              />
              <aside className="side" aria-label="Anomaly detail">
                {selected ? (
                  <>
                    <h2>{selected.id}</h2>
                    <p>
                      <strong>{selected.kind}</strong> · {SEV[selected.severity]} · {selected.status}
                    </p>
                    <p>Reasons: {selected.reasons.join(", ")}</p>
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
