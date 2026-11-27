import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Play } from "lucide-react";
import { GateBadge, StatusBadge } from "@/components/Badges";
import { DEFAULT_EVALUATORS, EvaluatorPicker } from "@/components/EvaluatorPicker";
import { PageHeader } from "@/components/PageHeader";
import { Pager } from "@/components/Pager";
import { Empty, ErrorState, Loading } from "@/components/States";
import { toast } from "@/components/Toaster";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/input";
import { useApiMutation, useCurrentProjectId, useDatasets, useExperiments, useProject } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { Experiment } from "@/lib/types";
import { ago, ms, pct, usd } from "@/lib/utils";

function NewRun({ open, onOpenChange, projectId }: { open: boolean; onOpenChange: (o: boolean) => void; projectId: string }) {
  const navigate = useNavigate();
  const project = useProject(projectId);
  const datasets = useDatasets(projectId);
  const [dataset, setDataset] = useState("");
  const [model, setModel] = useState("");
  const [judge, setJudge] = useState("");
  const [concurrency, setConcurrency] = useState(4);
  const [name, setName] = useState("");
  const [evaluators, setEvaluators] = useState<string[]>(DEFAULT_EVALUATORS);
  const models = project.data?.models ?? [];
  const run = useApiMutation(() => api<Experiment>("/evaluations/run", { method: "POST", json: {
    project_id: projectId, dataset: dataset || datasets.data?.[0]?.name, model: model || models[0]?.name,
    evaluators: evaluators.map((type) => (type === "judge" ? { type, criterion: "correctness" } : { type })),
    judge_model: judge || null, name: name || null, settings: { concurrency } } }), ["experiments"]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange} wide title="Run an evaluation" description="The run is recorded with its exact dataset version and configuration so it can be reproduced.">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run.mutate(undefined, {
        onSuccess: (exp) => { toast.success("Evaluation started"); onOpenChange(false); navigate(`/experiments/${exp.id}`); }, onError: toast.error }); }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Dataset" htmlFor="r-ds"><Select id="r-ds" value={dataset} onChange={(e) => setDataset(e.target.value)}>
            {datasets.data?.map((d) => <option key={d.id} value={d.name}>{d.name} (v{d.latest_version}, {d.case_count} cases)</option>)}</Select></Field>
          <Field label="Model configuration" htmlFor="r-model"><Select id="r-model" value={model} onChange={(e) => setModel(e.target.value)}>
            {models.map((m) => <option key={m.name} value={m.name}>{m.name} ({m.model})</option>)}</Select></Field>
          <Field label="Judge model (optional)" htmlFor="r-judge"><Select id="r-judge" value={judge} onChange={(e) => setJudge(e.target.value)}>
            <option value="">None</option>{models.map((m) => <option key={m.name} value={m.name}>{m.name}</option>)}</Select></Field>
          <Field label="Concurrency" htmlFor="r-conc"><Input id="r-conc" type="number" min={1} max={32} value={concurrency} onChange={(e) => setConcurrency(Number(e.target.value))} /></Field>
          <div className="sm:col-span-2"><Field label="Name (optional)" htmlFor="r-name"><Input id="r-name" value={name} onChange={(e) => setName(e.target.value)} /></Field></div>
        </div>
        <EvaluatorPicker value={evaluators} onChange={setEvaluators} />
        <div className="flex justify-end"><Button variant="primary" disabled={!models.length || !datasets.data?.length || !evaluators.length || run.isPending}><Play size={14} />Start evaluation</Button></div>
      </form>
    </Dialog>
  );
}

export default function Experiments() {
  const projectId = useCurrentProjectId();
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [open, setOpen] = useState(false);
  const exps = useExperiments(projectId, { status: status || undefined, offset });
  return (
    <>
      <PageHeader title="Experiments" description="Every evaluation run, with its scores, cost and gate outcome."
        actions={<Button variant="primary" disabled={!projectId} onClick={() => setOpen(true)}><Play size={14} />Run evaluation</Button>} />
      {!projectId ? <Empty title="Choose or create a project first" /> : (
        <>
          <div className="mb-3 w-44"><Field label="Status" htmlFor="e-status"><Select id="e-status" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
            <option value="">All</option>{["running", "queued", "completed", "failed", "cancelled"].map((s) => <option key={s}>{s}</option>)}</Select></Field></div>
          {exps.error ? <ErrorState error={exps.error} /> : exps.isLoading ? <Loading /> : !exps.data?.items.length ? (
            <Empty title="No experiments yet" action={<Button variant="primary" onClick={() => setOpen(true)}>Run evaluation</Button>}>Run an evaluation to see results here.</Empty>
          ) : (
            <div className="panel overflow-x-auto">
              <table className="w-full">
                <thead className="border-b border-line"><tr>{["Name", "Model", "Status", "Pass rate", "p95", "Est. cost", "Gate", "Started"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
                <tbody>{exps.data.items.map((e) => (
                  <tr key={e.id} className="border-b border-line/60 last:border-0 hover:bg-raised/40">
                    <td className="td max-w-xs"><Link to={`/experiments/${e.id}`} className="block truncate font-medium hover:text-heat">{e.name}</Link></td>
                    <td className="td text-muted">{e.model_name}</td>
                    <td className="td"><StatusBadge status={e.status} />{e.status === "running" && <span className="ml-2 text-2xs text-muted tabular-nums">{e.completed_cases}/{e.total_cases}</span>}</td>
                    <td className="td tabular-nums">{pct(e.summary?.pass_rate)}</td>
                    <td className="td tabular-nums text-muted">{ms(e.summary?.latency_p95_ms)}</td>
                    <td className="td tabular-nums text-muted">{usd(e.summary?.total_cost_usd)}</td>
                    <td className="td"><GateBadge passed={e.gate_passed} /></td>
                    <td className="td text-xs text-muted">{ago(e.created_at)}</td>
                  </tr>))}</tbody>
              </table>
              <Pager offset={offset} limit={50} total={exps.data.total} onChange={setOffset} />
            </div>
          )}
        </>
      )}
      {projectId && <NewRun open={open} onOpenChange={setOpen} projectId={projectId} />}
    </>
  );
}
