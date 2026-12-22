import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { Money } from "../components/Money";
import { ReleaseForm } from "../components/ReleaseForm";
import { StateChip } from "../components/StatusBadge";
import { ErrorState, QueryBoundary } from "../components/states";
import type { Explanation, ExplainDepth } from "../types/api";
import { formatAge, formatDateTime } from "../utils/format";

export function ExplanationPanel({ caseId, initial }: { caseId: number; initial: Explanation | null }) {
  const m = useMutation({ mutationFn: (depth: ExplainDepth) => api.explain(caseId, depth) });
  const ex = m.data ?? initial;
  return (
    <section aria-label="AI explanation">
      <h2>AI explanation · advisory</h2>
      <p className="muted">Advisory text only. It never changes a figure, a state or a release.</p>
      <div className="toolbar">
        <button type="button" onClick={() => m.mutate("quick")} disabled={m.isPending}>
          Explain (quick)
        </button>
        <button type="button" onClick={() => m.mutate("deep")} disabled={m.isPending}>
          Explain in depth
        </button>
      </div>
      {m.isPending ? (
        <div role="status" className="dv-panel dv-explain-skel" aria-live="polite">
          <span>Generating explanation…</span>
          <div className="skeleton" style={{ width: "90%" }} />
          <div className="skeleton" style={{ width: "75%" }} />
          <div className="skeleton" style={{ width: "60%" }} />
        </div>
      ) : null}
      {m.error ? <ErrorState error={m.error} /> : null}
      {ex ? (
        <article className="card">
          <p>
            <strong>{ex.summary}</strong>
          </p>
          <p>
            Likely cause: <code>{ex.likely_cause}</code> · confidence {ex.confidence} · source {ex.source}
            {ex.source === "FALLBACK" ? " (deterministic template, not AI)" : ""}
          </p>
          <ul>
            {ex.evidence_points.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
          <p>Recommended: {ex.recommended_action}</p>
          <p>Auto-resolves if: {ex.auto_resolves_if}</p>
        </article>
      ) : null}
    </section>
  );
}

export function CasePage() {
  const { caseId = "" } = useParams();
  const id = Number(caseId);
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["case", id], queryFn: () => api.getCase(id) });
  return (
    <QueryBoundary query={q}>
      {(c) => (
        <section>
          <p>
            <Link to="/quarantine">← Queue</Link>
          </p>
          <h1>
            Case #{c.case_id} · {c.store_id} {c.store_name} · {c.business_date}
          </h1>
          <p>
            <span className="ops-chips">
              {c.reason_codes.map((r) => (
                <span key={r} className="dv-code" title={`Rule ${r}`}>
                  {r}
                </span>
              ))}
            </span>{" "}
            {c.status === "OPEN" ? <StateChip tone="bad">Open</StateChip> : <StateChip tone="good">{c.status === "RELEASED" ? "Released" : "Auto-resolved"}</StateChip>}{" "}
            <span className={`age-pill${c.status === "OPEN" && c.age_hours >= 72 ? " is-bad" : c.status === "OPEN" && c.age_hours >= 24 ? " is-warn" : ""}`}>open {formatAge(c.age_hours)}</span> since {formatDateTime(c.opened_at)} ·{" "}
            <Link to={`/stores/${c.store_id}/${c.business_date}`}>Open store-day</Link> · <Link to={`/lineage/${c.store_id}/${c.business_date}`}>Lineage</Link>
          </p>
          {c.last_published ? (
            <p>
              Last published: v{c.last_published.version} {c.last_published.status} <Money value={c.last_published.net_sales} /> {c.last_published.is_override ? <span className="badge flag override">⚠ Override</span> : null}
            </p>
          ) : null}
          {c.status !== "OPEN" ? (
            <p className="banner">
              Resolved: {c.resolution_action} by {c.resolved_by} at {formatDateTime(c.resolved_at)}. Note: {c.resolution_note}
              {c.resolution_action === "OVERRIDE_PUBLISH" ? <span className="badge flag override">⚠ Override</span> : null}
            </p>
          ) : null}
          <h2>Evidence</h2>
          <DataTable
            caption="Failing rules"
            rows={c.evidence.failing_rules}
            rowKey={(r) => `${r.till_id}-${r.rule_code}`}
            empty="No failing rules recorded."
            columns={[
              { key: "t", header: "Till", render: (r) => <Link to={`/stores/${c.store_id}/${c.business_date}/tills/${r.till_id}`}>{r.till_id}</Link> },
              { key: "r", header: "Rule", render: (r) => `${r.rule_code} ${r.name}` },
              { key: "e", header: "Expected", align: "right", render: (r) => (r.is_money ? `${r.expected_value ?? "-"} paise` : (r.expected_value ?? "-")) },
              { key: "a", header: "Actual", align: "right", render: (r) => (r.is_money ? `${r.actual_value ?? "-"} paise` : (r.actual_value ?? "-")) },
            ]}
          />
          {c.evidence.conflicts.length > 0 ? (
            <DataTable
              caption="Conflicts"
              rows={c.evidence.conflicts}
              rowKey={(x) => x.key + x.field}
              columns={[
                { key: "k", header: "Key", render: (x) => x.key },
                { key: "f", header: "Field", render: (x) => x.field },
                { key: "o", header: "Existing", render: (x) => x.old_value },
                { key: "n", header: "Incoming", render: (x) => x.new_value },
                { key: "fi", header: "Files", render: (x) => <><Link to={`/lineage/${c.store_id}/${c.business_date}`}>#{x.existing_file_id}</Link> vs #{x.incoming_file_id}</> },
              ]}
            />
          ) : null}
          <DataTable
            caption="Files"
            rows={c.evidence.files}
            rowKey={(f) => f.file_id}
            empty="No files."
            columns={[
              { key: "i", header: "File", render: (f) => `#${f.file_id}` },
              { key: "t", header: "Till", render: (f) => f.till_id },
              { key: "s", header: "Status", render: (f) => f.status },
              { key: "r", header: "Received", render: (f) => formatDateTime(f.received_at) },
            ]}
          />
          {c.evidence.rejected_rows.length > 0 ? (
            <p>Rejected rows: {c.evidence.rejected_rows.map((r) => `file ${r.file_id} line ${r.source_line_no} (${r.error_code})`).join("; ")}</p>
          ) : null}
          <ExplanationPanel caseId={c.case_id} initial={c.explanation} />
          <h2>Release</h2>
          {c.status === "OPEN" ? (
            <ReleaseForm
              actions={c.available_actions}
              onSubmit={async (action, note) => {
                await api.release(c.case_id, action, note);
                await qc.invalidateQueries({ queryKey: ["case", id] });
                await qc.invalidateQueries({ queryKey: ["quarantine"] });
              }}
            />
          ) : (
            <p className="muted">This case is already {c.status.toLowerCase()}.</p>
          )}
        </section>
      )}
    </QueryBoundary>
  );
}
