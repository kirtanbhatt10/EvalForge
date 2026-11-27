import { EntityBars, TrendLine } from "@/components/Charts";
import { PageHeader } from "@/components/PageHeader";
import { Empty, ErrorState, Loading } from "@/components/States";
import { useCosts, useCurrentProjectId } from "@/hooks/queries";
import { ms, pct, usd, usdTick } from "@/lib/utils";

export default function Costs() {
  const projectId = useCurrentProjectId();
  const costs = useCosts(projectId);
  if (costs.isLoading) return <Loading />;
  if (costs.error) return <ErrorState error={costs.error} />;
  const { series, by_model } = costs.data!;
  const order = by_model.map((m) => m.model_name);
  const idx = (n: string) => order.indexOf(n);
  return (
    <>
      <PageHeader title="Cost Analytics" description="Token usage, latency and estimated spend per run and per model configuration. Every cost is an estimate from the pricing you configure." />
      {!series.length ? <Empty title="No completed runs yet">Costs appear after the first evaluation finishes.</Empty> : (
        <div className="space-y-6">
          <div className="grid gap-3 lg:grid-cols-2">
            <TrendLine title="Estimated cost per 100 cases, by run" format={usd} tickFormat={usdTick}
              data={series.map((s, i) => ({ name: `#${i + 1} ${s.model_name}`, value: s.cost_per_100_cases_usd }))} />
            <TrendLine title="Latency p95, by run" format={ms}
              data={series.map((s, i) => ({ name: `#${i + 1} ${s.model_name}`, value: s.latency_p95_ms }))} />
          </div>
          {by_model.length > 1 && by_model.length <= 5 && (
            <div className="grid gap-3 md:grid-cols-3">
              <EntityBars title="Estimated cost per 100 cases" data={by_model.map((m) => ({ name: m.model_name, value: m.cost_per_100_cases_usd }))} format={usd} tickFormat={usdTick} colorIndex={idx} />
              <EntityBars title="Average latency p95" data={by_model.map((m) => ({ name: m.model_name, value: m.avg_latency_p95_ms }))} format={ms} colorIndex={idx} />
              <EntityBars title="Average pass rate" data={by_model.map((m) => ({ name: m.model_name, value: m.avg_pass_rate }))} format={(v) => pct(v, 0)} colorIndex={idx} />
            </div>
          )}
          <section><h2 className="mb-2 text-sm font-semibold">By model configuration</h2>
            <div className="panel overflow-x-auto"><table className="w-full text-sm">
              <thead className="border-b border-line"><tr>{["Model", "Runs", "Cases", "Avg pass rate", "Avg p95", "Tokens", "Errors", "Retries", "Est. total", "Est. per 100 cases"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
              <tbody>{by_model.map((m) => (
                <tr key={m.model_name} className="border-b border-line/60 last:border-0">
                  <td className="td font-medium">{m.model_name}</td><td className="td tabular-nums">{m.experiments}</td><td className="td tabular-nums">{m.cases}</td>
                  <td className="td tabular-nums">{pct(m.avg_pass_rate)}</td><td className="td tabular-nums">{ms(m.avg_latency_p95_ms)}</td><td className="td tabular-nums">{m.tokens}</td>
                  <td className="td tabular-nums">{m.errors}</td><td className="td tabular-nums">{m.retries}</td><td className="td tabular-nums">{usd(m.total_cost_usd)}</td><td className="td tabular-nums">{usd(m.cost_per_100_cases_usd)}</td>
                </tr>))}</tbody></table></div></section>
          <section><h2 className="mb-2 text-sm font-semibold">Per run</h2>
            <div className="panel overflow-x-auto"><table className="w-full text-sm">
              <thead className="border-b border-line"><tr>{["Run", "Model", "Provider", "Requests", "Input tokens", "Output tokens", "p50", "p95", "Errors", "Est. cost"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
              <tbody>{[...series].reverse().map((s) => (
                <tr key={s.experiment_id} className="border-b border-line/60 last:border-0">
                  <td className="td max-w-xs truncate">{s.name}</td><td className="td">{s.model_name}</td><td className="td text-muted">{s.provider}</td>
                  <td className="td tabular-nums">{s.requests}</td><td className="td tabular-nums">{s.input_tokens}</td><td className="td tabular-nums">{s.output_tokens}</td>
                  <td className="td tabular-nums">{ms(s.latency_p50_ms)}</td><td className="td tabular-nums">{ms(s.latency_p95_ms)}</td><td className="td tabular-nums">{s.errors}</td><td className="td tabular-nums">{usd(s.total_cost_usd)}</td>
                </tr>))}</tbody></table></div></section>
          <p className="text-xs text-muted">{costs.data!.note} Requests include retries.</p>
        </div>
      )}
    </>
  );
}
