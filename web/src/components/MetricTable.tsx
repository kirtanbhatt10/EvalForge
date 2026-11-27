import { KindBadge } from "@/components/Badges";
import type { Summary } from "@/lib/types";
import { num, pct } from "@/lib/utils";

export function MetricTable({ summary }: { summary: Summary }) {
  const rows = Object.values(summary.metrics);
  const judged = rows.some((m) => m.kind === "model" || m.kind === "heuristic");
  return (
    <div className="panel overflow-x-auto">
      <table className="w-full">
        <thead className="border-b border-line">
          <tr><th className="th">Metric</th><th className="th">Kind</th><th className="th text-right">Mean</th>
            <th className="th text-right">Pass rate</th><th className="th text-right">Scored</th><th className="th text-right">Errors</th></tr>
        </thead>
        <tbody>
          {rows.map((m) => (
            <tr key={m.name} className="border-b border-line/60 last:border-0">
              <td className="td font-medium">{m.name}</td>
              <td className="td"><KindBadge kind={m.kind} /></td>
              <td className="td text-right tabular-nums">{num(m.mean)}</td>
              <td className="td text-right tabular-nums">{pct(m.pass_rate)}</td>
              <td className="td text-right tabular-nums">{m.count}</td>
              <td className="td text-right tabular-nums">{m.errors || ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {judged && (
        <p className="border-t border-line px-3 py-2 text-2xs text-muted">
          Heuristic and model-judged scores are estimates, not verified facts. Review borderline cases.
        </p>
      )}
    </div>
  );
}
