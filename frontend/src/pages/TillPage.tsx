import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router-dom";
import { StoreBreadcrumbs } from "../components/Breadcrumbs";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { FileRows } from "../components/FileRows";
import { Money } from "../components/Money";
import { QueryBoundary } from "../components/states";
import type { TrailerFigures } from "../types/api";
import { formatDateTime } from "../utils/format";

function ruleValue(v: number | null): string {
  return v === null ? "-" : String(v);
}

export function TillPage() {
  const { store = "", date = "", till = "" } = useParams();
  const q = useQuery({ queryKey: ["till", store, date, till], queryFn: () => api.getTill(store, date, till) });
  const [chosen, setChosen] = useState<number | null>(null);
  return (
    <QueryBoundary query={q}>
      {(d) => {
        const fileId = chosen ?? d.rows_file_id;
        const rows: { label: string; t: (f: TrailerFigures) => string; money: boolean }[] = [
          { label: "Transactions", t: (f) => String(f.txn_count), money: false },
          { label: "Lines", t: (f) => String(f.line_count), money: false },
          { label: "Sales", t: (f) => f.sales, money: true },
          { label: "Returns", t: (f) => f.returns, money: true },
          { label: "Net sales", t: (f) => f.net_sales, money: true },
          { label: "Cash", t: (f) => f.cash, money: true },
          { label: "Card", t: (f) => f.card, money: true },
          { label: "UPI", t: (f) => f.upi, money: true },
        ];
        return (
          <section>
            <StoreBreadcrumbs store={store} date={date} tail={[{ label: `Till ${till}` }]} />
            <h1>
              Till {d.till_id} · {d.store_id} · {d.business_date}
            </h1>
            <h2>Files received</h2>
            <DataTable
              caption="Files"
              rows={d.files}
              rowKey={(f) => `${f.file_id}-${f.received_at}-${f.is_replay}`}
              empty="No files received for this till-day."
              columns={[
                { key: "n", header: "File", render: (f) => <button type="button" className="link" onClick={() => setChosen(f.file_id)}>{f.original_name}</button> },
                { key: "s", header: "Status", render: (f) => (f.status === "REJECTED" ? `✗ REJECTED ${f.reject_code ?? ""} ${f.reject_detail ?? ""}` : f.status === "PARSED_INCOMPLETE" ? "◐ PARSED_INCOMPLETE" : `✓ ${f.status}`) },
                { key: "r", header: "Kind", render: (f) => (f.is_replay ? "↻ Replay" : "First receipt") },
                { key: "at", header: "Received", render: (f) => formatDateTime(f.received_at) },
                { key: "rows", header: "Rows", align: "right", render: (f) => f.record_rows ?? "-" },
              ]}
            />
            <h2>Trailer vs loaded</h2>
            {d.trailer ? (
              <table className="table">
                <caption className="sr-only">Trailer compared with loaded rows</caption>
                <thead>
                  <tr>
                    <th scope="col">Figure</th>
                    <th scope="col" className="num">Trailer (till's own)</th>
                    <th scope="col" className="num">Loaded</th>
                    <th scope="col">Match</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((r) => {
                    const a = r.t(d.trailer as TrailerFigures);
                    const b = r.t(d.loaded);
                    return (
                      <tr key={r.label}>
                        <th scope="row">{r.label}</th>
                        <td className="num">{r.money ? <Money value={a} /> : a}</td>
                        <td className="num">{r.money ? <Money value={b} /> : b}</td>
                        <td>{a === b ? "✓" : "✗"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            ) : (
              <p className="muted">No trailer loaded for this till-day (✗ R01 cannot pass).</p>
            )}
            <h2>Rules</h2>
            <DataTable
              caption="Rule results"
              rows={d.rules}
              rowKey={(r) => r.rule_code}
              columns={[
                { key: "c", header: "Rule", render: (r) => `${r.rule_code} ${r.name}` },
                { key: "p", header: "Result", render: (r) => (r.passed ? <span className="tone-good">✓ Pass</span> : <span className="tone-bad">✗ Fail</span>) },
                { key: "e", header: "Expected", align: "right", render: (r) => (r.is_money && r.expected_value !== null ? `${r.expected_value} paise` : ruleValue(r.expected_value)) },
                { key: "a", header: "Actual", align: "right", render: (r) => (r.is_money && r.actual_value !== null ? `${r.actual_value} paise` : ruleValue(r.actual_value)) },
              ]}
            />
            <h2>Rows{fileId !== null ? ` of file ${fileId}` : ""}</h2>
            {fileId !== null ? <FileRows key={fileId} fileId={fileId} /> : <p className="muted">No file with rows.</p>}
          </section>
        );
      }}
    </QueryBoundary>
  );
}
