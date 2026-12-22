import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { QueryBoundary } from "../components/states";
import { TrendChart } from "../components/TrendChart";
import { useAppState } from "../state/appState";
import { useRange } from "../state/useRange";
import { compactPaise } from "../utils/format";

export function MonitoringPage() {
  const range = useRange();
  const { grain } = useAppState();
  const q = useQuery({ queryKey: ["q-trends", range, grain], queryFn: () => api.getQualityTrends(range, grain) });
  return (
    <section>
      <h1>Monitoring &amp; Trends</h1>
      <p className="muted">Grouped per {grain}: change the grouping in the filter bar.</p>
      <QueryBoundary query={q}>
        {(d) => (
          <>
            <h2>Store-days</h2>
            <TrendChart
              caption={`Published and quarantined store-days per ${d.grain}`}
              data={d.items}
              series={[
                { key: "published", label: "Published", color: "#10b981" },
                { key: "quarantined", label: "Quarantined", color: "#dc2626" },
              ]}
            />
            <h2>Files</h2>
            <TrendChart
              caption={`Files and late files per ${d.grain}`}
              data={d.items}
              series={[
                { key: "files", label: "Files", color: "#7c3aed" },
                { key: "late_files", label: "Late files", color: "#f59e0b" },
              ]}
            />
            <h2>Clean net sales</h2>
            <TrendChart caption={`Clean net sales per ${d.grain}`} data={d.items} series={[{ key: "net_sales_paise", label: "Net sales", color: "#0ea5e9" }]} format={compactPaise} />
          </>
        )}
      </QueryBoundary>
    </section>
  );
}
