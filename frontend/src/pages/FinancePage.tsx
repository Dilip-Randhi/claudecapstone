import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { IssuesBanner } from "../components/IssuesBanner";
import { Kpi } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { TrendChart } from "../components/TrendChart";
import { useAppState } from "../state/appState";
import { useRange } from "../state/useRange";
import { compactPaise } from "../utils/format";

export function FinancePage() {
  const range = useRange();
  const { grain } = useAppState();
  const q = useQuery({ queryKey: ["finance", range, grain], queryFn: () => api.getFinance(range, grain) });
  return (
    <section>
      <h1>Financial Dashboard</h1>
      <p className="muted">Clean data only: published, reconciled store-days. Quarantined days are excluded and listed.</p>
      <QueryBoundary query={q}>
        {(d) => (
          <>
            <IssuesBanner excluded={d.excluded.store_days} />
            <div className="tiles">
              <Kpi label="Net sales" value={d.totals.net_sales} tone="info" hint={`${d.range.from} to ${d.range.to}`} />
              <Kpi label="Sales" value={d.totals.sales} />
              <Kpi label="Returns" value={d.totals.returns} />
              <Kpi label="Cash" value={d.totals.cash} />
              <Kpi label="Card" value={d.totals.card} />
              <Kpi label="UPI" value={d.totals.upi} />
              <Kpi label="Final store-days" value={d.totals.final_days} tone="good" />
              <Kpi label="Provisional store-days" value={d.totals.provisional_days} tone="warn" />
              <Kpi label="Restatements" value={d.restatements} />
            </div>
            <h2>Net sales by {d.grain}</h2>
            <TrendChart caption={`Net sales per ${d.grain}`} data={d.trend} series={[{ key: "net_sales_paise", label: "Net sales", color: "#7c3aed" }]} format={compactPaise} />
            <h2>Tender mix</h2>
            <figure className="chart" aria-label="Net sales by tender">
              <ResponsiveContainer width="100%" height={200}>
                <BarChart data={d.trend}>
                  <CartesianGrid strokeDasharray="3 3" />
                  <XAxis dataKey="bucket" />
                  <YAxis tickFormatter={compactPaise} width={70} />
                  <Tooltip formatter={(v) => (typeof v === "number" ? compactPaise(v) : String(v))} />
                  <Bar dataKey="cash_paise" name="Cash" stackId="t" fill="#7c3aed" isAnimationActive={false} />
                  <Bar dataKey="card_paise" name="Card" stackId="t" fill="#0ea5e9" isAnimationActive={false} />
                  <Bar dataKey="upi_paise" name="UPI" stackId="t" fill="#10b981" isAnimationActive={false} />
                </BarChart>
              </ResponsiveContainer>
            </figure>
            <h2>Store ranking</h2>
            <DataTable
              caption="Stores by net sales"
              rows={d.ranking}
              rowKey={(r) => r.store_id}
              columns={[
                { key: "s", header: "Store", render: (r) => `${r.store_id} ${r.store_name}` },
                { key: "n", header: "Net sales", align: "right", render: (r) => r.net_sales },
              ]}
            />
            {d.excluded.store_days > 0 ? (
              <>
                <h2>Excluded store-days (quarantined)</h2>
                <DataTable
                  caption="Excluded store-days"
                  rows={d.excluded.items}
                  rowKey={(r) => `${r.store_id}-${r.business_date}`}
                  columns={[
                    { key: "s", header: "Store-day", render: (r) => <Link to={`/stores/${r.store_id}/${r.business_date}`}>{r.store_id} {r.business_date}</Link> },
                    { key: "u", header: "Note", render: (r) => (r.under_review ? "⚑ Last published version kept, under review" : "Never published") },
                  ]}
                />
              </>
            ) : null}
          </>
        )}
      </QueryBoundary>
    </section>
  );
}
