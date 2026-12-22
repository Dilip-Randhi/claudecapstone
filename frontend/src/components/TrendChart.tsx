import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

export interface Series {
  key: string;
  label: string;
  color: string;
}

/** A line chart of server-supplied numbers; `format` only shortens axis ticks (display, no arithmetic). */
export function TrendChart({ data, series, format, caption }: { data: object[]; series: Series[]; format?: (v: number) => string; caption: string }) {
  if (data.length === 0) return <div className="state empty">∅ No data for this range.</div>;
  return (
    <figure className="chart" aria-label={caption}>
      <ResponsiveContainer width="100%" height={240}>
        <LineChart data={data}>
          <CartesianGrid strokeDasharray="3 3" />
          <XAxis dataKey="bucket" />
          <YAxis tickFormatter={format} width={70} />
          <Tooltip formatter={(v) => (typeof v === "number" && format ? format(v) : String(v))} />
          <Legend />
          {series.map((s) => (
            <Line key={s.key} type="monotone" dataKey={s.key} name={s.label} stroke={s.color} dot={false} strokeWidth={2} isAnimationActive={false} />
          ))}
        </LineChart>
      </ResponsiveContainer>
      <figcaption className="sr-only">{caption}</figcaption>
    </figure>
  );
}
