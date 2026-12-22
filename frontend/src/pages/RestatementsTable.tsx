import { Link } from "react-router-dom";
import { useCarry } from "../state/useCarry";
import { DataTable } from "../components/DataTable";
import { Money } from "../components/Money";
import type { Restatement } from "../types/api";
import { formatDateTime } from "../utils/format";

export function RestatementsTable({ rows }: { rows: Restatement[] }) {
  const carry = useCarry();
  return (
    <DataTable
      caption="Restatements"
      rows={rows}
      rowKey={(r) => r.restatement_id}
      empty="No restatements."
      columns={[
        { key: "at", header: "At", render: (r) => formatDateTime(r.at) },
        { key: "sd", header: "Store-day", render: (r) => <Link to={`/stores/${r.store_id}/${r.business_date}`} state={carry}>{r.store_id} {r.business_date}</Link> },
        { key: "sev", header: "Severity", render: (r) => (r.severity === "HIGH" ? "✗ HIGH" : "INFO") },
        { key: "v", header: "Versions", render: (r) => <Link to={`/lineage/${r.store_id}/${r.business_date}?version=${r.to_version}`} state={carry}>v{r.from_version} → v{r.to_version}</Link> },
        { key: "o", header: "Before", align: "right", render: (r) => <Money value={r.old_net} /> },
        { key: "n", header: "After", align: "right", render: (r) => <Money value={r.new_net} /> },
        { key: "d", header: "Change", align: "right", render: (r) => <Money value={r.delta} /> },
        { key: "rc", header: "Reason", render: (r) => r.reason_code },
      ]}
    />
  );
}
