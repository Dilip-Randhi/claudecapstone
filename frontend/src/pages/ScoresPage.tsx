import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { DataTable, type Column } from "../components/DataTable";
import { ScoreBar } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { useRange } from "../state/useRange";
import type { DimensionName, StoreScore } from "../types/api";
import { formatPct10 } from "../utils/format";

const DIMS: { key: DimensionName; label: string }[] = [
  { key: "complete", label: "Complete" },
  { key: "consistent", label: "Consistent" },
  { key: "valid", label: "Valid" },
  { key: "timely", label: "Timely" },
  { key: "unique", label: "Unique" },
  { key: "integrity", label: "Integrity" },
];

export function ScoresPage() {
  const range = useRange();
  const q = useQuery({ queryKey: ["q-scores", range], queryFn: () => api.getQualityScores(range) });
  const columns: Column<StoreScore>[] = [
    { key: "s", header: "Store", render: (r) => `${r.store_id} ${r.store_name}` },
    ...DIMS.map((m) => ({
      key: m.key,
      header: m.label,
      render: (r: StoreScore) => <ScoreBar tenths={r[`${m.key}_pct10`]} text={formatPct10(r[`${m.key}_pct10`])} />,
    })),
    { key: "h", header: "Health", render: (r) => <strong>{formatPct10(r.health_pct10)}</strong> },
  ];
  return (
    <section>
      <h1>DQ Scores</h1>
      <QueryBoundary query={q} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <>
            <p>
              Overall health <strong>{formatPct10(d.overall.health_pct10)}</strong>
            </p>
            <DataTable caption="Quality dimensions per store" rows={d.items} rowKey={(r) => r.store_id} columns={columns} />
          </>
        )}
      </QueryBoundary>
    </section>
  );
}
