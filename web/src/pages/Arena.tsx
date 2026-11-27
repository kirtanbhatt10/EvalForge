import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Download, Swords } from "lucide-react";
import { StatusBadge } from "@/components/Badges";
import { EntityBars } from "@/components/Charts";
import { DEFAULT_EVALUATORS, EvaluatorPicker } from "@/components/EvaluatorPicker";
import { PageHeader } from "@/components/PageHeader";
import { Pager } from "@/components/Pager";
import { Empty, ErrorState, Loading } from "@/components/States";
import { toast } from "@/components/Toaster";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/input";
import { useQuery } from "@tanstack/react-query";
import { useApiMutation, useCurrentProjectId, useDatasets, useExperiments, useProject } from "@/hooks/queries";
import { api, qs } from "@/lib/api";
import type { CaseResult, Experiment } from "@/lib/types";
import { cn, download, ms, pct, usd, usdTick } from "@/lib/utils";

interface ArenaCases { models: string[]; total: number; offset: number; cases: { case_id: string; results: Record<string, CaseResult | null> }[] }

function Comparison({ group, members, projectId }: { group: string; members: Experiment[]; projectId: string }) {
  const [offset, setOffset] = useState(0);
  const done = members.every((m) => !["running", "queued"].includes(m.status));
  const cases = useQuery({
    queryKey: ["arena-cases", group, offset, done], enabled: done,
    queryFn: () => api<ArenaCases>(`/arena/${group}/cases${qs({ project_id: projectId, offset, limit: 10 })}`),
  });
  const order = members.map((m) => m.model_name);
  const idx = (n: string) => order.indexOf(n);
  const metric = (k: "pass_rate" | "latency_p95_ms" | "cost_per_100_cases_usd") =>
    members.map((m) => ({ name: m.model_name, value: (m.summary?.[k] as number | null | undefined) ?? null }));
  const rec = members[0]?.reproducibility;
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted">Same inputs for every model: <span className="text-ink">{rec?.dataset_name} v{rec?.dataset_version}</span>, identical evaluators.</p>
      {!done && <div className="panel p-4 text-sm">{members.map((m) => <p key={m.id}>{m.model_name}: {m.completed_cases} of {m.total_cases} cases</p>)}</div>}
      {done && (
        <>
          <div className="grid gap-3 md:grid-cols-3">
            <EntityBars title="Pass rate" data={metric("pass_rate")} format={(v) => pct(v, 0)} colorIndex={idx} />
            <EntityBars title="Latency p95" data={metric("latency_p95_ms")} format={ms} colorIndex={idx} />
            <EntityBars title="Estimated cost per 100 cases" data={metric("cost_per_100_cases_usd")} format={usd} tickFormat={usdTick} colorIndex={idx} />
          </div>
          <div className="panel overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="border-b border-line"><tr><th className="th">Model</th><th className="th">Pass rate</th><th className="th">Failed</th><th className="th">p95</th><th className="th">Tokens</th><th className="th">Est. cost</th><th className="th" /></tr></thead>
              <tbody>{members.map((m) => (
                <tr key={m.id} className="border-b border-line/60 last:border-0">
                  <td className="td font-medium">{m.model_name}</td><td className="td tabular-nums">{pct(m.summary?.pass_rate)}</td>
                  <td className="td tabular-nums">{(m.summary?.failed ?? 0) + (m.summary?.errored ?? 0)}</td>
                  <td className="td tabular-nums">{ms(m.summary?.latency_p95_ms)}</td>
                  <td className="td tabular-nums">{(m.summary?.input_tokens ?? 0) + (m.summary?.output_tokens ?? 0)}</td>
                  <td className="td tabular-nums">{usd(m.summary?.total_cost_usd)}</td>
                  <td className="td text-right"><Link className="text-xs text-heat hover:underline" to={`/experiments/${m.id}`}>Open run</Link></td>
                </tr>))}</tbody>
            </table>
            <p className="border-t border-line px-3 py-2 text-2xs text-muted">Costs are estimates from the pricing configured on each model.</p>
          </div>
          <section>
            <div className="mb-2 flex items-center justify-between"><h3 className="text-sm font-semibold">Side by side</h3>
              <Button size="sm" onClick={() => download(`arena-${group.slice(0, 8)}.json`, JSON.stringify({ group, models: members, cases: cases.data }, null, 2), "application/json")}><Download size={14} />Export comparison</Button></div>
            {cases.error ? <ErrorState error={cases.error} /> : !cases.data ? <Loading /> : (
              <div className="panel overflow-x-auto">
                <table className="w-full table-fixed">
                  <thead className="border-b border-line"><tr><th className="th w-36">Case</th>{order.map((m) => <th key={m} className="th">{m}</th>)}</tr></thead>
                  <tbody>{cases.data.cases.map((c) => (
                    <tr key={c.case_id} className="border-b border-line/60 last:border-0">
                      <td className="td break-all font-mono text-xs">{c.case_id}</td>
                      {order.map((m) => {
                        const r = c.results[m];
                        return (
                          <td key={m} className={cn("td border-l border-line/60", r && r.status !== "pass" && "bg-fail/5")}>
                            {r ? <><StatusBadge status={r.status} /><p className="mt-1.5 line-clamp-4 font-mono text-xs text-muted">{r.output ?? r.error}</p></> : "—"}
                          </td>);
                      })}
                    </tr>))}</tbody>
                </table>
                <Pager offset={offset} limit={10} total={cases.data.total} onChange={setOffset} />
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}

export default function Arena() {
  const projectId = useCurrentProjectId();
  const project = useProject(projectId);
  const datasets = useDatasets(projectId);
  const exps = useExperiments(projectId, { limit: 200 });
  const [dataset, setDataset] = useState("");
  const [models, setModels] = useState<string[]>([]);
  const [evaluators, setEvaluators] = useState<string[]>(DEFAULT_EVALUATORS);
  const [group, setGroup] = useState<string | null>(null);
  const groups = useMemo(() => {
    const g = new Map<string, Experiment[]>();
    for (const e of exps.data?.items ?? []) if (e.group_id) g.set(e.group_id, [...(g.get(e.group_id) ?? []), e]);
    return [...g.entries()].map(([id, members]) => ({ id, members: members.sort((a, b) => a.created_at.localeCompare(b.created_at)) }));
  }, [exps.data]);
  const current = groups.find((g) => g.id === group) ?? groups[0];
  const run = useApiMutation(() => api<{ group_id: string }>("/arena/run", { method: "POST", json: {
    project_id: projectId, dataset: dataset || datasets.data?.[0]?.name, models, evaluators: evaluators.map((type) => ({ type })) } }), ["experiments"]);

  if (!projectId) return <><PageHeader title="Model Arena" /><Empty title="Choose or create a project first" /></>;
  return (
    <>
      <PageHeader title="Model Arena" description="Run one dataset version through several model configurations and compare quality, latency and cost." />
      <form className="panel mb-6 grid gap-4 p-4 lg:grid-cols-[1fr_1fr_2fr]" onSubmit={(e) => { e.preventDefault(); run.mutate(undefined, {
        onSuccess: (r) => { setGroup(r.group_id); toast.success("Arena run started"); }, onError: toast.error }); }}>
        <Field label="Dataset" htmlFor="a-ds"><Select id="a-ds" value={dataset} onChange={(e) => setDataset(e.target.value)}>
          {datasets.data?.map((d) => <option key={d.id} value={d.name}>{d.name} (v{d.latest_version})</option>)}</Select></Field>
        <fieldset><legend className="label">Models (2 to 5)</legend>
          <div className="max-h-56 space-y-1 overflow-y-auto rounded border border-line p-2">
            {project.data?.models.map((m) => (
              <label key={m.name} className="flex items-center gap-2 text-sm">
                <input type="checkbox" className="accent-[rgb(var(--heat))]" checked={models.includes(m.name)} disabled={!models.includes(m.name) && models.length >= 5}
                  onChange={(e) => setModels(e.target.checked ? [...models, m.name] : models.filter((x) => x !== m.name))} />{m.name}
              </label>))}
          </div></fieldset>
        <div className="space-y-3"><EvaluatorPicker value={evaluators} onChange={setEvaluators} />
          <div className="flex justify-end"><Button variant="primary" disabled={models.length < 2 || !evaluators.length || run.isPending}><Swords size={14} />Compare models</Button></div></div>
      </form>
      {exps.isLoading ? <Loading /> : !groups.length ? <Empty title="No comparisons yet">Choose at least two model configurations above.</Empty> : (
        <>
          <div className="mb-4 w-full max-w-md"><Field label="Comparison" htmlFor="a-group"><Select id="a-group" value={current?.id} onChange={(e) => setGroup(e.target.value)}>
            {groups.map((g) => <option key={g.id} value={g.id}>{g.members.map((m) => m.model_name).join(" vs ")} on {g.members[0].reproducibility.dataset_name}</option>)}</Select></Field></div>
          {current && <Comparison key={current.id} group={current.id} members={current.members} projectId={projectId} />}
        </>
      )}
    </>
  );
}
