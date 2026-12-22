import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { StoreBreadcrumbs } from "../components/Breadcrumbs";
import { useCarry } from "../state/useCarry";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { Money } from "../components/Money";
import { FlagBadges, StatusBadge } from "../components/StatusBadge";
import { QueryBoundary } from "../components/states";
import { formatAge, formatDateTime } from "../utils/format";
import { RestatementsTable } from "./RestatementsTable";

export function StorePage() {
  const { store = "", date = "" } = useParams();
  const carry = useCarry();
  const q = useQuery({ queryKey: ["store-day", store, date], queryFn: () => api.getStoreDay(store, date) });
  return (
    <QueryBoundary query={q}>
      {(d) => {
        const lineage = `/lineage/${d.store_id}/${d.business_date}`;
        return (
          <section>
            <StoreBreadcrumbs store={d.store_id} date={d.business_date} />
            <h1>
              {d.store_id} {d.store_name} · {d.business_date}
            </h1>
            <p>
              <StatusBadge status={d.status} /> <FlagBadges overdue={d.overdue} underReview={d.under_review} override={d.current?.is_override} /> Tills received {d.tills_received}/{d.tills_expected}, reconciled {d.tills_reconciled}
            </p>
            {d.last_published_notice ? (
              <div role="note" className="banner warn">
                ⚑ {d.last_published_notice}
              </div>
            ) : null}
            {d.open_case ? (
              <div className="banner error">
                ✗ Open quarantine case <Link to={`/quarantine/${d.open_case.case_id}`}>#{d.open_case.case_id}</Link> ({d.open_case.reason_codes.join(", ")}), open {formatAge(d.open_case.age_hours)}
              </div>
            ) : null}
            <h2>Current figures</h2>
            {d.current ? (
              <dl className="totals">
                <dt>Net sales</dt>
                <dd>
                  <Link to={lineage} state={carry}>
                    <Money value={d.current.net_sales} paise={d.current.net_sales_paise} />
                  </Link>{" "}
                  (v{d.current.version}, {d.current.status})
                </dd>
                <dt>Sales / returns / discount</dt>
                <dd>
                  <Money value={d.current.sales} /> / <Money value={d.current.returns} /> / <Money value={d.current.discount} />
                </dd>
                <dt>Cash / card / UPI</dt>
                <dd>
                  <Money value={d.current.cash} /> / <Money value={d.current.card} /> / <Money value={d.current.upi} />
                </dd>
                <dt>Transactions / lines</dt>
                <dd>
                  {d.current.txn_count} / {d.current.line_count}
                </dd>
              </dl>
            ) : (
              <p className="muted">Nothing published yet for this store-day.</p>
            )}
            <h2>Tills</h2>
            <div className="cards">
              {d.tills.map((t) => (
                <article key={t.till_id} className="card">
                  <h3>
                    <Link to={`/stores/${d.store_id}/${d.business_date}/tills/${t.till_id}`} state={carry}>Till {t.till_id}</Link>
                  </h3>
                  <p>{!t.received ? "○ Not received" : t.reconciled ? "✓ Reconciled" : `✗ Failed ${t.rules_failed.join(", ")}`}</p>
                  <p>
                    Trailer <Money value={t.trailer_net_sales} />
                  </p>
                  <p>
                    Loaded <Money value={t.loaded_net_sales} />
                  </p>
                  <p className="muted">
                    {t.files} file{t.files === 1 ? "" : "s"}
                  </p>
                </article>
              ))}
            </div>
            <h2>Version history</h2>
            <DataTable
              caption="Published versions"
              rows={d.versions}
              rowKey={(v) => v.version}
              empty="No versions published."
              columns={[
                { key: "v", header: "Version", render: (v) => <Link to={`${lineage}?version=${v.version}`} state={carry}>v{v.version}</Link> },
                { key: "s", header: "Status", render: (v) => <>{v.status}{v.is_override ? " ⚠ override" : ""}</> },
                { key: "n", header: "Net", align: "right", render: (v) => <Money value={v.net_sales} paise={v.net_sales_paise} /> },
                { key: "t", header: "Tills", render: (v) => `${v.tills_reported}/${v.tills_expected}` },
                { key: "p", header: "Published", render: (v) => formatDateTime(v.published_at) },
                { key: "x", header: "Superseded", render: (v) => (v.superseded_at ? formatDateTime(v.superseded_at) : "current") },
              ]}
            />
            <h2>Restatements</h2>
            <RestatementsTable rows={d.restatements} />
            <h2>State transitions</h2>
            <DataTable
              caption="State transitions"
              rows={d.transitions}
              rowKey={(t) => t.at + t.to_status}
              columns={[
                { key: "a", header: "At", render: (t) => formatDateTime(t.at) },
                { key: "f", header: "From", render: (t) => t.from_status ?? "-" },
                { key: "t", header: "To", render: (t) => t.to_status },
                { key: "r", header: "Reason", render: (t) => `${t.actor}: ${t.reason}` },
              ]}
            />
          </section>
        );
      }}
    </QueryBoundary>
  );
}
