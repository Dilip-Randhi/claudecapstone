import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Link } from "react-router-dom";
import { api } from "../api";
import { ApiError } from "../api/client";
import { DataTable } from "../components/DataTable";
import { Money } from "../components/Money";
import { ErrorState, LoadingState, QueryBoundary } from "../components/states";
import { useAppState } from "../state/appState";
import { addDays } from "../utils/dates";
import { compactPaise, formatDateTime } from "../utils/format";
import { RestatementsTable } from "./RestatementsTable";

const GREEN = "#15803d";
const AMBER = "#d97706";

function Tile({ label, children, to }: { label: string; children: ReactNode; to?: string }) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className="tile-value">{to ? <Link to={to}>{children}</Link> : children}</div>
    </div>
  );
}

export function HeadOfficePage() {
  const { date } = useAppState();
  const metrics = useQuery({ queryKey: ["metrics", date], queryFn: () => api.getMetrics(date ?? undefined) });
  const effDate = metrics.data?.date ?? date ?? undefined;
  const daily = useQuery({
    queryKey: ["daily", effDate],
    queryFn: () => api.getDailySales(addDays(effDate as string, -13), effDate as string),
    enabled: effDate !== undefined,
  });
  const restate = useQuery({ queryKey: ["restatements", "recent"], queryFn: () => api.listRestatements({}) });
  const chaos = useQuery({ queryKey: ["chaos"], queryFn: () => api.getChaos(), retry: false });
  const stores = useQuery({ queryKey: ["stores", effDate], queryFn: () => api.listStores(effDate), enabled: effDate !== undefined });
  const [asOfInput, setAsOfInput] = useState("");
  const [asOf, setAsOf] = useState<string | undefined>(undefined);
  const asOfQ = useQuery({
    queryKey: ["sales-as-of", effDate, asOf],
    queryFn: () => api.getSales({ date: effDate, as_of: asOf }),
    enabled: effDate !== undefined && asOf !== undefined,
  });

  return (
    <section>
      <h1>Head office{effDate ? ` · ${effDate}` : ""}</h1>
      <QueryBoundary query={metrics}>
        {(m) => (
          <div className="tiles">
            <Tile label="Chain net published" to="/">
              <Money value={m.chain_net_published} paise={m.chain_net_published_paise} />
            </Tile>
            <Tile label="✓ Store-days final" to="/">{m.store_days_final}</Tile>
            <Tile label="◐ Store-days provisional" to="/">{m.store_days_provisional}</Tile>
            <Tile label="✗ Held back" to="/quarantine">{m.held_back}</Tile>
            <Tile label={`Freshness by ${m.freshness.deadline_local}`}>
              {m.freshness.published_by_0600}/{m.freshness.store_days_with_files_by_0200} {m.freshness.breaches > 0 ? `✗ ${m.freshness.breaches} breach` : "✓ on time"}
            </Tile>
            <Tile label="Restatements 24h">
              {m.restatements_24h} ({m.restatements_final_24h} after FINAL)
            </Tile>
          </div>
        )}
      </QueryBoundary>

      <h2>Net sales, last 14 days</h2>
      <QueryBoundary query={daily} isEmpty={(d) => d.items.length === 0} emptyMessage="No sales in this period.">
        {(d) => (
          <>
            <div className="chart" role="img" aria-label="Stacked bar chart of daily net sales, final in green and provisional in amber">
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={d.items}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="date" tickFormatter={(v: string) => v.slice(5)} />
                  <YAxis tickFormatter={(v: number) => compactPaise(v)} width={70} />
                  <Tooltip />
                  <Bar dataKey="final_paise" stackId="a" fill={GREEN} name="✓ Final (paise)" isAnimationActive={false} />
                  <Bar dataKey="provisional_paise" stackId="a" fill={AMBER} name="◐ Provisional (paise)" isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </div>
            <p className="legend-inline">
              <span className="swatch" style={{ background: GREEN }} /> ✓ Final <span className="swatch" style={{ background: AMBER }} /> ◐ Provisional
            </p>
            <details>
              <summary>Chart data as a table</summary>
              <DataTable
                caption="Daily net sales"
                rows={d.items}
                rowKey={(r) => r.date}
                columns={[
                  { key: "d", header: "Date", render: (r) => r.date },
                  { key: "f", header: "Final", align: "right", render: (r) => <Money value={r.final} /> },
                  { key: "p", header: "Provisional", align: "right", render: (r) => <Money value={r.provisional} /> },
                ]}
              />
            </details>
          </>
        )}
      </QueryBoundary>

      <h2>As-of view</h2>
      <form
        className="toolbar"
        onSubmit={(e) => {
          e.preventDefault();
          setAsOf(asOfInput ? `${asOfInput}:00Z` : undefined);
        }}
      >
        <label>
          Figures as they stood at (UTC)
          <input type="datetime-local" value={asOfInput} onChange={(e) => setAsOfInput(e.target.value)} />
        </label>
        <button type="submit" disabled={!asOfInput}>Show</button>
      </form>
      {asOf === undefined ? <p className="muted">Pick a time to see the figures that were current then.</p> : null}
      {asOf !== undefined && asOfQ.isPending ? <LoadingState /> : null}
      {asOfQ.error ? <ErrorState error={asOfQ.error} /> : null}
      {asOfQ.data ? (
        <p data-testid="as-of-result">
          As of {formatDateTime(asOf)}: final <Money value={asOfQ.data.totals.final} />, provisional <Money value={asOfQ.data.totals.provisional} />, held back {asOfQ.data.totals.held_back_store_days}
        </p>
      ) : null}

      <h2>Store-days</h2>
      <QueryBoundary query={stores}>
        {(s) => (
          <DataTable
            caption="Net by store"
            rows={s.items}
            rowKey={(r) => r.store_id}
            columns={[
              { key: "s", header: "Store", render: (r) => <Link to={`/stores/${r.store_id}/${s.date}`}>{r.store_id} {r.store_name}</Link> },
              { key: "st", header: "State", render: (r) => r.status },
              { key: "n", header: "Net (click for lineage)", align: "right", render: (r) => (r.net_sales === null ? <Money value={null} /> : <Link to={`/lineage/${r.store_id}/${s.date}`}><Money value={r.net_sales} paise={r.net_sales_paise} /></Link>) },
            ]}
          />
        )}
      </QueryBoundary>

      <h2>Recent restatements</h2>
      <QueryBoundary query={restate} isEmpty={(d) => d.items.length === 0} emptyMessage="No restatements.">
        {(d) => <RestatementsTable rows={d.items.slice(0, 10)} />}
      </QueryBoundary>

      <h2>Chaos scorecard</h2>
      {chaos.isPending ? <LoadingState /> : null}
      {chaos.error ? (
        chaos.error instanceof ApiError && chaos.error.status === 404 ? <p className="muted">No chaos scorecard yet. Run make chaos.</p> : <ErrorState error={chaos.error} onRetry={() => void chaos.refetch()} />
      ) : null}
      {chaos.data ? (
        <div>
          <p>
            Seed {chaos.data.seed} · {chaos.data.faults_handled_correctly}/{chaos.data.faults_injected} faults handled ({chaos.data.handling_rate_pct}%) · invariants {chaos.data.invariants_passed}/{chaos.data.invariants_total}{" "}
            {chaos.data.invariants_passed === chaos.data.invariants_total ? "✓" : "✗"}
          </p>
          <DataTable
            caption="Chaos by fault"
            rows={chaos.data.by_fault}
            rowKey={(f) => f.fault}
            columns={[
              { key: "f", header: "Fault", render: (f) => f.fault },
              { key: "i", header: "Injected", align: "right", render: (f) => f.injected },
              { key: "h", header: "Handled", align: "right", render: (f) => (f.handled === f.injected ? `✓ ${f.handled}` : `✗ ${f.handled}`) },
              { key: "e", header: "Expected", render: (f) => f.expected },
              { key: "a", header: "Actual", render: (f) => f.actual },
            ]}
          />
        </div>
      ) : null}
    </section>
  );
}
