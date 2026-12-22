import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { CHART } from "../utils/chart";
import { EmptyState } from "./states";

export interface Series {
  key: string;
  label: string;
  color: string;
}

export const CHART_AXIS = { stroke: CHART.grid, tick: { fill: CHART.axis, fontSize: 12 }, tickLine: false } as const;
export const CHART_TOOLTIP = {
  contentStyle: { borderRadius: 10, border: `1px solid ${CHART.grid}`, boxShadow: "0 4px 14px rgba(19,26,47,0.08)", fontSize: 13 },
  cursor: { stroke: CHART.grid },
} as const;

/** A line chart of server-supplied numbers; `format` only shortens axis ticks (display, no arithmetic). */
export function TrendChart({ data, series, format, caption }: { data: object[]; series: Series[]; format?: (v: number) => string; caption: string }) {
  if (data.length === 0) return <EmptyState message="No data for this range." />;
  return (
    <figure className="chart" aria-label={caption}>
      <ResponsiveContainer width="100%" height={240}>
        <LineChart data={data}>
          <CartesianGrid stroke={CHART.grid} strokeDasharray="3 3" vertical={false} />
          <XAxis dataKey="bucket" {...CHART_AXIS} />
          <YAxis tickFormatter={format} width={70} {...CHART_AXIS} axisLine={false} />
          <Tooltip {...CHART_TOOLTIP} formatter={(v) => (typeof v === "number" && format ? format(v) : String(v))} />
          <Legend />
          {series.map((s) => (
            <Line key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={s.color} dot={false} strokeWidth={2.5} isAnimationActive={false} />
          ))}
        </LineChart>
      </ResponsiveContainer>
      <figcaption className="sr-only">{caption}</figcaption>
    </figure>
  );
}
