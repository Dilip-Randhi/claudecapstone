import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { PageHead } from "../components/data/DataViz";
import { StateChip } from "../components/StatusBadge";
import { QueryBoundary } from "../components/states";
import type { CaseStatus } from "../types/api";
import { formatAge, formatDateTime } from "../utils/format";

const REASONS = ["R01", "R02", "R03", "R04", "R05", "R06", "R07", "R08"];

export function QuarantinePage() {
  const [status, setStatus] = useState<CaseStatus>("OPEN");
  const [reason, setReason] = useState("");
  const [store, setStore] = useState("");
  const [minAge, setMinAge] = useState("");
  const q = useQuery({
    queryKey: ["quarantine", status, reason, store, minAge],
    queryFn: () => api.listQuarantine({ status, reason: reason || undefined, store: store.trim() || undefined, min_age_hours: minAge ? Number(minAge) : undefined }),
  });
  return (
    <section>
      <PageHead title="Quarantine queue" lead="Store-days the pipeline could not prove. They stay out of finance totals until a case is released or resolves itself. Oldest cases first." />
      <div className="toolbar">
        <label>
          Status
          <select value={status} onChange={(e) => setStatus(e.target.value as CaseStatus)}>
            <option value="OPEN">Open</option>
            <option value="RELEASED">Released</option>
            <option value="AUTO_RESOLVED">Auto-resolved</option>
          </select>
        </label>
        <label>
          Reason
          <select value={reason} onChange={(e) => setReason(e.target.value)}>
            <option value="">Any</option>
            {REASONS.map((r) => (
              <option key={r}>{r}</option>
            ))}
          </select>
        </label>
        <label>
          Store
          <input value={store} onChange={(e) => setStore(e.target.value.toUpperCase())} placeholder="S003" size={6} />
        </label>
        <label>
          Older than (hours)
          <input type="number" min={0} value={minAge} onChange={(e) => setMinAge(e.target.value)} />
        </label>
      </div>
      <QueryBoundary query={q} isEmpty={(d) => d.items.length === 0} emptyMessage="No quarantine cases match these filters.">
        {(d) => (
          <DataTable
            caption="Quarantine cases"
            rows={d.items}
            rowKey={(c) => c.case_id}
            columns={[
              { key: "id", header: "Case", render: (c) => <Link to={`/quarantine/${c.case_id}`}>#{c.case_id}</Link> },
              { key: "s", header: "Store-day", render: (c) => `${c.store_id} ${c.store_name} · ${c.business_date}` },
              { key: "r", header: "Reasons", render: (c) => <span className="ops-chips">{c.reason_codes.map((r) => <span key={r} className="dv-code" title={`Rule ${r}`}>{r}</span>)}</span> },
              { key: "a", header: "Age", render: (c) => <span className={`age-pill${c.status === "OPEN" && c.age_hours >= 72 ? " is-bad" : c.status === "OPEN" && c.age_hours >= 24 ? " is-warn" : ""}`}>{formatAge(c.age_hours)}</span> },
              { key: "o", header: "Opened", render: (c) => formatDateTime(c.opened_at) },
              { key: "st", header: "Status", render: (c) => (c.status === "OPEN" ? <StateChip tone="bad">Open</StateChip> : c.status === "RELEASED" ? <StateChip tone="good">Released</StateChip> : <StateChip tone="info">Auto-resolved</StateChip>) },
            ]}
          />
        )}
      </QueryBoundary>
    </section>
  );
}
