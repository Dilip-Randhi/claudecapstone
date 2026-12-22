import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { DataTable } from "../components/DataTable";
import { PageHead } from "../components/data/DataViz";
import { ScoreBar } from "../components/Kpi";
import { QueryBoundary } from "../components/states";
import { StateChip } from "../components/StatusBadge";
import { useAppState } from "../state/appState";
import { useRange } from "../state/useRange";
import { formatPct10 } from "../utils/format";

export function DatasetsPage() {
  const range = useRange();
  const { dataset, setDataset } = useAppState();
  const all = { ...range, store: undefined };
  const q = useQuery({ queryKey: ["q-scores", all], queryFn: () => api.getQualityScores(all) });
  return (
    <section>
      <PageHead title="Datasets" lead="One dataset per store, weakest first. Select one to scope every Data Engineering page to it." />
      <QueryBoundary query={q} isEmpty={(d) => d.items.length === 0}>
        {(d) => (
          <DataTable
            caption="Datasets (stores)"
            rows={[...d.items].sort((a, b) => a.health_pct10 - b.health_pct10)}
            rowKey={(r) => r.store_id}
            columns={[
              { key: "s", header: "Dataset", render: (r) => `${r.store_id} ${r.store_name}` },
              { key: "st", header: "Status", render: (r) => (r.health_pct10 >= 950 ? <StateChip tone="good">Healthy</StateChip> : r.health_pct10 >= 800 ? <StateChip tone="warn">Watch</StateChip> : <StateChip tone="bad">At risk</StateChip>) },
              { key: "h", header: "Health", render: (r) => <ScoreBar tenths={r.health_pct10} text={formatPct10(r.health_pct10)} /> },
              {
                key: "a",
                header: "Filter",
                render: (r) =>
                  dataset === r.store_id ? (
                    <button type="button" className="link" onClick={() => setDataset("")}>
                      Clear filter
                    </button>
                  ) : (
                    <button type="button" className="link" onClick={() => setDataset(r.store_id)}>
                      Use this dataset
                    </button>
                  ),
              },
            ]}
          />
        )}
      </QueryBoundary>
    </section>
  );
}
