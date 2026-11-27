import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAppStore } from "@/stores/app";

// Validated categorical order (CVD + contrast checked for both surfaces). Assigned by
// entity in fixed order, never cycled; more than five series fold into a table only.
const SERIES = {
  dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b"],
  light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"],
};

export function useSeriesColors() {
  return SERIES[useAppStore((s) => s.theme)];
}

const axis = { stroke: "rgb(var(--muted))", fontSize: 11, tickLine: false, axisLine: false } as const;

function TooltipBox({ active, payload, label, format }: {
  active?: boolean; payload?: { value: number; payload: Record<string, unknown> }[]; label?: string; format: (v: number) => string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded border border-line bg-surface px-2.5 py-1.5 text-xs shadow-lg">
      <p className="font-medium text-ink">{label ?? String(payload[0].payload.name)}</p>
      <p className="text-muted">{format(payload[0].value)}</p>
    </div>
  );
}

/** One measure across named entities (e.g. models). Colour = entity identity. */
export function EntityBars({ title, data, format, colorIndex, tickFormat }: {
  title: string; data: { name: string; value: number | null }[]; format: (v: number) => string;
  tickFormat?: (v: number) => string;
  colorIndex: (name: string) => number;
}) {
  const colors = useSeriesColors();
  const rows = data.filter((d) => d.value !== null) as { name: string; value: number }[];
  return (
    <figure className="panel p-3">
      <figcaption className="mb-2 text-xs font-medium text-muted">{title}</figcaption>
      <div className="h-44" role="img" aria-label={`${title}: ${rows.map((r) => `${r.name} ${format(r.value)}`).join(", ")}`}>
        <ResponsiveContainer>
          <BarChart data={rows} margin={{ top: 18, right: 8, bottom: 0, left: -12 }} barCategoryGap="28%">
            <CartesianGrid vertical={false} stroke="rgb(var(--line))" strokeDasharray="2 4" />
            <XAxis dataKey="name" {...axis} interval={0} />
            <YAxis {...axis} tickFormatter={(v) => (tickFormat ?? format)(Number(v))} width={56} />
            <Tooltip cursor={{ fill: "rgb(var(--raised))" }} content={<TooltipBox format={format} />} />
            <Bar dataKey="value" radius={[4, 4, 0, 0]} maxBarSize={44} isAnimationActive={false}
              label={{ position: "top", fontSize: 11, fill: "rgb(var(--ink))", formatter: (v: number) => format(v) }}>
              {rows.map((r) => <Cell key={r.name} fill={colors[colorIndex(r.name) % colors.length]} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}

/** A single measure over time (single series: the title names it, no legend). */
export function TrendLine({ title, data, format, tickFormat }: {
  title: string; data: { name: string; value: number | null }[]; format: (v: number) => string;
  tickFormat?: (v: number) => string;
}) {
  const colors = useSeriesColors();
  return (
    <figure className="panel p-3">
      <figcaption className="mb-2 text-xs font-medium text-muted">{title}</figcaption>
      <div className="h-48" role="img" aria-label={`${title}, ${data.length} runs`}>
        <ResponsiveContainer>
          <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: -12 }}>
            <CartesianGrid vertical={false} stroke="rgb(var(--line))" strokeDasharray="2 4" />
            <XAxis dataKey="name" {...axis} hide={data.length > 12} />
            <YAxis {...axis} tickFormatter={(v) => (tickFormat ?? format)(Number(v))} width={56} />
            <Tooltip cursor={{ stroke: "rgb(var(--muted))", strokeDasharray: "3 3" }} content={<TooltipBox format={format} />} />
            <Line dataKey="value" stroke={colors[0]} strokeWidth={2} dot={{ r: 4, strokeWidth: 2, stroke: "rgb(var(--surface))" }}
              activeDot={{ r: 5 }} connectNulls isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </figure>
  );
}
