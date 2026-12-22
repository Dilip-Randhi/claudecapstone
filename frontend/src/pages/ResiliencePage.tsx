import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { ApiError } from "../api/client";
import { ChartCard, MetricCard, PageHead } from "../components/data/DataViz";
import { DataTable } from "../components/DataTable";
import { Icon } from "../components/icons";
import { ErrorState, LoadingState } from "../components/states";
import { StateChip } from "../components/StatusBadge";
import type { ChaosScorecard } from "../types/api";
import { formatDateTime } from "../utils/format";

const FAULT_LABEL: Record<string, string> = {
  DUPLICATE_EXACT: "Exact duplicate file",
  DUPLICATE_REEXPORT: "Re-exported file",
  DUPLICATE_FILE: "Duplicate file",
  TRUNCATED_CLEAN: "Truncated at a row boundary",
  TRUNCATED_MIDROW: "Truncated mid-row",
  TRUNCATED_FILE: "Truncated file",
  TRAILER_TAMPER: "Trailer tampered",
  BAD_HEADER: "Bad header",
  CONFLICT: "Conflicting content for a key",
  LATE: "Late arrival",
  LATE_FILE: "Late arrival",
  MISSING: "Missing file",
  OUT_OF_ORDER: "Out-of-order delivery",
};
const label = (f: string) => FAULT_LABEL[f] ?? f;

function Empty() {
  return (
    <div className="dv-panel dv-empty-guide">
      <h2>No resilience scorecard yet</h2>
      <p>
        The scorecard is produced by fault injection: the generator corrupts, duplicates, truncates and delays till files on purpose, the pipeline processes them, and the evaluation checks that every fault was handled the documented way. Generate it once and reload this page:
      </p>
      <pre>{"python -m eval.chaos\n# or\nmake chaos SEED=42"}</pre>
      <p className="muted">Only synthetic data is used. The scorecard is a file under eval/results and is read, never written, by the app.</p>
    </div>
  );
}

function Board({ c }: { c: ChaosScorecard }) {
  const m = c.metrics ?? {};
  const wrong = m.wrong_published_store_days ?? 0;
  const naive = c.baseline_naive?.wrong_published_store_days;
  const allHandled = c.faults_handled_correctly === c.faults_injected;
  const inv = c.invariants_passed === c.invariants_total;
  const good = allHandled && inv && wrong === 0;
  return (
    <>
      <div className={`dv-verdict ${good ? "is-good" : "is-bad"}`} role="status">
        <Icon name={good ? "shield" : "warning"} size={32} />
        <div>
          <strong>{good ? "Every injected fault was handled correctly" : "Some faults were not handled as documented"}</strong>
          {c.faults_handled_correctly} of {c.faults_injected} faults handled ({c.handling_rate_pct}%) · invariants {c.invariants_passed}/{c.invariants_total} {inv ? "hold" : "violated"} · seed {c.seed}
          {c.profile ? ` · ${c.profile} profile` : ""}
          {c.days ? ` · ${c.days} days` : ""} · generated {formatDateTime(c.generated_at)}
        </div>
      </div>
      <div className="dv-grid kpis">
        <MetricCard
          index={0}
          label="Faults handled"
          definition="Injected faults whose observed outcome matched the documented outcome (replay ignored, quarantined, restated...)."
          value={`${c.handling_rate_pct}%`}
          hint={`${c.faults_handled_correctly} of ${c.faults_injected}`}
          status={allHandled ? { tone: "good", text: "All handled" } : { tone: "bad", text: "Gaps" }}
          tone={allHandled ? "good" : "bad"}
        />
        <MetricCard
          index={1}
          label="Wrong figures published"
          definition="Store-days published whose figures differ from the synthetic ground record. Must be zero: we publish only what we can prove."
          value={wrong}
          hint={naive === undefined ? undefined : `a naive loader publishes ${naive} wrong`}
          status={wrong === 0 ? { tone: "good", text: "Zero" } : { tone: "bad", text: "Wrong" }}
          tone={wrong === 0 ? "good" : "bad"}
        />
        {m.quarantine_recall_pct !== undefined ? (
          <MetricCard index={2} label="Quarantine recall" definition="Share of truly faulty store-days that were quarantined rather than published." value={`${m.quarantine_recall_pct}%`} hint={`${m.false_quarantines ?? 0} clean days wrongly held (${m.false_quarantine_rate_pct ?? "0"}%)`} tone="good" />
        ) : null}
        {m.lineage_completeness_pct !== undefined ? (
          <MetricCard index={3} label="Lineage completeness" definition="Published figures traceable to a file and line." value={`${m.lineage_completeness_pct}%`} tone="info" />
        ) : null}
        {m.replay_changed_nothing !== undefined ? (
          <MetricCard
            index={4}
            label="Replay changed nothing"
            definition="Re-running the whole input produced byte-identical published results (idempotence)."
            value={m.replay_changed_nothing ? "Yes" : "No"}
            status={m.replay_changed_nothing ? { tone: "good", text: "Idempotent" } : { tone: "bad", text: "Drift" }}
            tone={m.replay_changed_nothing ? "good" : "bad"}
          />
        ) : null}
        {m.restatements !== undefined ? (
          <MetricCard index={5} label="Restatements" definition="Published store-days corrected by a late file. Correctness = restated figures equal the expected ones." value={m.restatements} hint={`${m.restatement_correctness_pct ?? "-"}% correct`} tone="info" />
        ) : null}
      </div>

      <div className="dv-grid main-side" style={{ gridTemplateColumns: "minmax(0, 1.5fr) minmax(0, 1fr)" }}>
        <ChartCard
          title="Fault types: injected and handled"
          subtitle="Each bar is full when every injected fault of that type was handled as expected"
          chart={
            <div role="list" aria-label="Faults handled per type">
              {c.by_fault.map((f) => (
                <div className="dv-fault-row" role="listitem" key={f.fault} title={`${f.handled} of ${f.injected} handled. Expected: ${f.expected}. Actual: ${f.actual}`}>
                  <span>{label(f.fault)}</span>
                  <span className="dv-bl-track" style={{ height: 8 }} aria-hidden="true">
                    <span className="dv-bl-fill" style={{ width: f.injected ? `${(f.handled / f.injected) * 100}%` : "0%", background: f.handled === f.injected ? "var(--dv-1)" : "var(--dv-2)" }} />
                  </span>
                  <span>{f.handled === f.injected ? <StateChip tone="good">{`${f.handled}/${f.injected}`}</StateChip> : <StateChip tone="bad">{`${f.handled}/${f.injected}`}</StateChip>}</span>
                </div>
              ))}
            </div>
          }
          table={
            <DataTable
              caption="Chaos by fault"
              rows={c.by_fault}
              rowKey={(f) => f.fault}
              columns={[
                { key: "f", header: "Fault", render: (f) => label(f.fault) },
                { key: "i", header: "Injected", align: "right", render: (f) => f.injected },
                { key: "h", header: "Handled", align: "right", render: (f) => (f.handled === f.injected ? `✓ ${f.handled}` : `✗ ${f.handled}`) },
                { key: "e", header: "Expected", render: (f) => f.expected },
                { key: "a", header: "Actual", render: (f) => f.actual },
              ]}
            />
          }
        />
        <div className="dv-panel">
          <h3>Against a naive loader</h3>
          <p className="muted" style={{ marginTop: 0 }}>
            The same faulty feed loaded by a pipeline without trailer checks, replays or quarantine.
          </p>
          <div className="dv-compare">
            <div className="is-ours">
              <div className="big">{wrong}</div>
              <strong>This pipeline</strong>
              <div className="muted">wrong store-days published</div>
            </div>
            <div className="is-naive">
              <div className="big">{naive ?? "-"}</div>
              <strong>Naive loader</strong>
              <div className="muted">wrong store-days published</div>
            </div>
          </div>
          {c.baseline_naive?.published_txn_count !== undefined && c.baseline_naive.truth_txn_count !== undefined ? (
            <p className="muted">
              The naive loader reported {c.baseline_naive.published_txn_count} transactions where the expected count is {c.baseline_naive.truth_txn_count}.
            </p>
          ) : null}
        </div>
      </div>
      {c.invariant_violations && c.invariant_violations.length > 0 ? (
        <div className="banner error" role="alert">
          Invariant violations: {c.invariant_violations.join("; ")}
        </div>
      ) : null}
    </>
  );
}

export function ResiliencePage() {
  const chaos = useQuery({ queryKey: ["chaos"], queryFn: () => api.getChaos(), retry: false });
  return (
    <section>
      <PageHead title="Resilience" lead="Proof that the pipeline survives late, duplicated, truncated and corrupted files: faults are injected on purpose and every outcome is checked against the expected result." />
      {chaos.isPending ? <LoadingState /> : null}
      {chaos.error ? chaos.error instanceof ApiError && chaos.error.status === 404 ? <Empty /> : <ErrorState error={chaos.error} onRetry={() => void chaos.refetch()} /> : null}
      {chaos.data ? <Board c={chaos.data} /> : null}
    </section>
  );
}
