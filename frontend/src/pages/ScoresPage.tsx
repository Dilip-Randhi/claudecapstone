import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { DataTable, type Column } from "../components/DataTable";
import { DeltaChip, Info, PageHead } from "../components/data/DataViz";
import { ScoreBar } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { useRange } from "../state/useRange";
import type { DimensionName, StoreScore } from "../types/api";
import { formatPct10 } from "../utils/format";

const DIMS: { key: DimensionName; label: string; def: string }[] = [
  { key: "complete", label: "Complete", def: "Tills that sent a file / tills expected." },
  { key: "consistent", label: "Consistent", def: "Pass rate of rules R02-R06." },
  { key: "valid", label: "Valid", def: "Records accepted / records received." },
  { key: "timely", label: "Timely", def: "Store-days not overdue." },
  { key: "unique", label: "Unique", def: "Store-days without an open key conflict." },
  { key: "integrity", label: "Integrity", def: "Pass rate of rules R01, R07, R08." },
];

export function ScoresPage() {
  const range = useRange();
  const q = useQuery({ queryKey: ["q-scores", range], queryFn: () => api.getQualityScores(range) });
  const sum = useQuery({ queryKey: ["q-summary", range], queryFn: () => api.getQualitySummary(range) });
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
      <PageHead title="Quality scores" lead="Six dimensions per store, weakest first. The weakest dimension tells you where to look; the Health page explains each definition." />
      <QueryBoundary query={q} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <>
            <p>
              Overall health <strong>{formatPct10(d.overall.health_pct10)}</strong> {sum.data ? <DeltaChip d={sum.data.health} kind="rate" better="up" /> : null}{" "}
              <Info text="Equal-weight average of the six dimensions across all stores in the range." />
            </p>
            <DataTable caption="Quality dimensions per store" rows={[...d.items].sort((a, b) => a.health_pct10 - b.health_pct10)} rowKey={(r) => r.store_id} columns={columns} />
          </>
        )}
      </QueryBoundary>
    </section>
  );
}
