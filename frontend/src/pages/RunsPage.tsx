import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { api } from "../api";
import { ApiError } from "../api/client";
import { DataTable } from "../components/DataTable";
import { PageHead } from "../components/data/DataViz";
import { QueryBoundary } from "../components/states";
import { useAuth } from "../state/auth";
import type { BackfillMode } from "../types/api";
import { formatDateTime } from "../utils/format";
import { StateChip } from "../components/StatusBadge";

function BackfillForm() {
  const qc = useQueryClient();
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [stores, setStores] = useState("");
  const [mode, setMode] = useState<BackfillMode>("REPUBLISH");
  const m = useMutation({
    mutationFn: () =>
      api.createBackfill({
        from_date: from,
        to_date: to,
        store_ids: stores.trim() ? stores.split(/[\s,]+/).filter(Boolean) : null,
        mode,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["backfills"] }),
  });
  const bad = from !== "" && to !== "" && to < from;
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!from || !to || bad) return;
    m.mutate();
  }
  return (
    <form onSubmit={submit} aria-label="Start backfill" className="form">
      <label>
        From <input type="date" value={from} onChange={(e) => setFrom(e.target.value)} required />
      </label>
      <label>
        To <input type="date" value={to} onChange={(e) => setTo(e.target.value)} required />
      </label>
      <label>
        Stores (optional, comma separated) <input value={stores} onChange={(e) => setStores(e.target.value)} placeholder="S001, S002" />
      </label>
      <label>
        Mode
        <select value={mode} onChange={(e) => setMode(e.target.value as BackfillMode)}>
          <option value="REPUBLISH">Republish</option>
          <option value="REINGEST">Re-ingest</option>
        </select>
      </label>
      {bad ? <p role="alert" className="error-text">✗ End date must not be before start date.</p> : null}
      <button type="submit" disabled={m.isPending || bad}>Start backfill</button>
      {m.error ? <p role="alert" className="error-text">✗ {m.error instanceof ApiError ? (m.error.problem.detail ?? m.error.problem.title) : "Failed"}</p> : null}
      {m.data ? <p role="status" className="ok-text">✓ Backfill #{m.data.backfill_id} requested.</p> : null}
    </form>
  );
}

export function RunsPage() {
  const { hasRole } = useAuth();
  const runs = useQuery({ queryKey: ["runs"], queryFn: () => api.listRuns() });
  const alerts = useQuery({ queryKey: ["alerts"], queryFn: () => api.listAlerts() });
  const backfills = useQuery({ queryKey: ["backfills"], queryFn: () => api.listBackfills() });
  return (
    <section>
      <PageHead title="Runs, alerts and backfills" lead="Every pipeline run is one transaction. Check what each run did, acknowledge alerts, and (admins) re-evaluate a date range." />
      <h2>Run history</h2>
      <QueryBoundary query={runs} isEmpty={(d) => d.items.length === 0} emptyMessage="No runs yet.">
        {(d) => (
          <DataTable
            caption="Pipeline runs"
            rows={d.items}
            rowKey={(r) => r.run_id}
            columns={[
              { key: "id", header: "Run", render: (r) => `#${r.run_id}` },
              { key: "m", header: "Mode", render: (r) => r.mode },
              { key: "s", header: "Status", render: (r) => (r.status === "SUCCEEDED" ? <StateChip tone="good">SUCCEEDED</StateChip> : r.status === "FAILED" ? <><StateChip tone="bad">FAILED</StateChip>{r.error ? ` ${r.error}` : ""}</> : <StateChip tone="warn">RUNNING</StateChip>) },
              { key: "st", header: "Started", render: (r) => formatDateTime(r.started_at) },
              { key: "du", header: "Seconds", align: "right", render: (r) => r.duration_seconds ?? "-" },
              { key: "f", header: "Files new/replay/rejected", render: (r) => `${r.files_new}/${r.files_replayed}/${r.files_rejected}` },
              { key: "sd", header: "Published/quarantined", render: (r) => `${r.store_days_published}/${r.store_days_quarantined}` },
            ]}
          />
        )}
      </QueryBoundary>
      <h2>Alerts</h2>
      <QueryBoundary query={alerts} isEmpty={(d) => d.items.length === 0} emptyMessage="No alerts.">
        {(d) => (
          <DataTable
            caption="Alerts"
            rows={d.items}
            rowKey={(a) => a.alert_id}
            columns={[
              { key: "sev", header: "Severity", render: (a) => (a.severity === "HIGH" ? <StateChip tone="bad">HIGH</StateChip> : a.severity === "WARN" ? <StateChip tone="warn" icon="warning">WARN</StateChip> : <StateChip tone="info">INFO</StateChip>) },
              { key: "c", header: "Code", render: (a) => a.code },
              { key: "w", header: "Store-day", render: (a) => (a.store_id ? `${a.store_id} ${a.business_date ?? ""}` : "-") },
              { key: "m", header: "Message", render: (a) => a.message },
              { key: "t", header: "At", render: (a) => formatDateTime(a.created_at) },
            ]}
          />
        )}
      </QueryBoundary>
      <h2>Backfills</h2>
      <QueryBoundary query={backfills} isEmpty={(d) => d.items.length === 0} emptyMessage="No backfills.">
        {(d) => (
          <DataTable
            caption="Backfills"
            rows={d.items}
            rowKey={(b) => b.backfill_id}
            columns={[
              { key: "id", header: "Backfill", render: (b) => `#${b.backfill_id}` },
              { key: "r", header: "Range", render: (b) => `${b.from_date} → ${b.to_date}` },
              { key: "m", header: "Mode", render: (b) => b.mode },
              { key: "s", header: "Status", render: (b) => (b.status === "DONE" ? <StateChip tone="good">Done</StateChip> : b.status === "FAILED" ? <StateChip tone="bad">Failed</StateChip> : <StateChip tone="warn">{b.status === "RUNNING" ? "Running" : "Pending"}</StateChip>) },
              { key: "p", header: "Checkpoints", render: (b) => <><progress max={b.progress.total} value={b.progress.done} aria-label={`Backfill ${b.backfill_id} progress`} /> {b.progress.done}/{b.progress.total}{b.progress.failed ? ` (✗ ${b.progress.failed} failed)` : ""}</> },
            ]}
          />
        )}
      </QueryBoundary>
      <h2>Start a backfill</h2>
      {hasRole("admin") ? <BackfillForm /> : <p className="muted">Starting a backfill requires the admin role.</p>}
    </section>
  );
}
