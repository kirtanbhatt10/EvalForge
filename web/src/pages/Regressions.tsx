import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { GitBranchPlus, Play, Trash2 } from "lucide-react";
import { SeverityBadge } from "@/components/Badges";
import { PageHeader } from "@/components/PageHeader";
import { Empty, ErrorState, Loading } from "@/components/States";
import { toast } from "@/components/Toaster";
import { VerdictLegend, VerdictStrip } from "@/components/VerdictStrip";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/input";
import { useApiMutation, useCompare, useCurrentProjectId, useExperiments, useProject, useRegressionCases, useVerdicts } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { CaseChange, Experiment, RegressionReport } from "@/lib/types";
import { cn, num, pct, shortId } from "@/lib/utils";

function Outputs({ c }: { c: CaseChange }) {
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {([["Baseline output", c.baseline_output, "border-pass/30"], ["New output", c.candidate_output, "border-fail/40"]] as const).map(([label, text, border]) => (
        <div key={label}><p className="label">{label}</p>
          <pre className={cn("max-h-40 overflow-auto whitespace-pre-wrap break-words rounded border bg-canvas p-2.5 font-mono text-xs", border)}>{text ?? "Not stored"}</pre></div>
      ))}
    </div>
  );
}

function NewFailure({ c, onSave }: { c: CaseChange; onSave: () => void }) {
  return (
    <li className="space-y-3 px-4 py-4">
      <div className="flex flex-wrap items-center gap-2">
        <SeverityBadge severity={c.severity} /><span className="font-mono text-sm">{c.case_id}</span>
        {c.tags.includes("security") && <span className="text-xs text-fail">security-tagged case</span>}
        <span className="text-xs text-muted">failed: {c.failed_metrics.join(", ") || "error"}</span>
        <Button size="sm" className="ml-auto" onClick={onSave}><GitBranchPlus size={14} />Save as regression test</Button>
      </div>
      <Outputs c={c} />
      <table className="text-xs"><tbody>{Object.entries(c.metric_diffs).map(([m, d]) => (
        <tr key={m}><td className="pr-4 text-muted">{m}</td><td className="pr-2 tabular-nums">{num(d.baseline, 2)}</td><td className="pr-2 text-muted">to</td>
          <td className={cn("tabular-nums", (d.candidate ?? 0) < (d.baseline ?? 0) && "text-fail")}>{num(d.candidate, 2)}</td></tr>))}</tbody></table>
    </li>
  );
}

function Report({ report, projectId, baseline, candidate }: { report: RegressionReport; projectId: string; baseline: Experiment; candidate: Experiment }) {
  const bv = useVerdicts(baseline.id);
  const cv = useVerdicts(candidate.id);
  const changed = useMemo(() => new Set(report.new_failures.map((c) => c.case_id)), [report]);
  const save = useApiMutation((caseIds: string[] | null) => api<unknown[]>("/regressions", { method: "POST", json: {
    project_id: projectId, experiment_id: candidate.id, case_ids: caseIds, baseline_experiment_id: baseline.id, suite: "default" } }), ["regressions"]);
  const saveCases = (ids: string[] | null) => save.mutate(ids, { onSuccess: (r) => toast.success(`Saved ${r.length} case(s) to the default regression suite`), onError: toast.error });
  return (
    <div className="space-y-6">
      <section className={cn("panel p-4", report.regressed ? "border-fail/50" : "border-pass/40")} aria-live="polite">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-base font-semibold">{report.regressed ? "Regression detected" : "No regression detected"}</h2>
          <SeverityBadge severity={report.severity} />
          <span className="text-sm text-muted">pass rate {pct(report.pass_rate.baseline)} to {pct(report.pass_rate.candidate)}</span>
        </div>
        {report.reasons.length > 0 && <ul className="mt-2 list-disc space-y-0.5 pl-5 text-sm">{report.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
        {report.security_regressions.length > 0 && report.pass_rate.candidate >= report.pass_rate.baseline && (
          <p className="mt-2 text-sm text-fail">The overall score did not drop, but a security case regressed. EvalForge never lets an aggregate hide that.</p>
        )}
        <div className="mt-4 space-y-2">
          <VerdictLegend />
          {bv.data && <div className="grid items-center gap-x-3 gap-y-1 sm:grid-cols-[6.5rem_1fr]"><span className="text-xs text-muted">Baseline</span><VerdictStrip results={bv.data} experimentId={baseline.id} label="Baseline" /></div>}
          {cv.data && <div className="grid items-center gap-x-3 gap-y-1 sm:grid-cols-[6.5rem_1fr]"><span className="text-xs text-muted">Candidate</span><VerdictStrip results={cv.data} experimentId={candidate.id} highlight={changed} label="Candidate" /></div>}
          {changed.size > 0 && <p className="text-2xs text-muted">Outlined cells passed in the baseline and fail now.</p>}
        </div>
      </section>

      <section className="panel overflow-x-auto"><table className="w-full">
        <thead className="border-b border-line"><tr><th className="th">Metric</th><th className="th">Category</th><th className="th text-right">Baseline</th><th className="th text-right">Candidate</th><th className="th text-right">Change</th><th className="th" /></tr></thead>
        <tbody>{report.metrics.map((m) => (
          <tr key={m.name} className="border-b border-line/60 last:border-0">
            <td className="td font-medium">{m.name}</td><td className="td text-muted">{m.category}</td>
            <td className="td text-right tabular-nums">{num(m.baseline)}</td><td className="td text-right tabular-nums">{num(m.candidate)}</td>
            <td className={cn("td text-right tabular-nums", (m.delta ?? 0) < 0 && "text-fail", (m.delta ?? 0) > 0 && "text-pass")}>{m.delta === null ? "—" : `${m.delta > 0 ? "+" : ""}${m.delta.toFixed(3)}`}{m.pct_change !== null && <span className="text-muted"> ({m.pct_change.toFixed(1)}%)</span>}</td>
            <td className="td">{m.regressed && <SeverityBadge severity={m.severity} />}</td>
          </tr>))}</tbody></table></section>

      <section>
        <div className="mb-2 flex items-center justify-between"><h3 className="text-sm font-semibold">New failures ({report.new_failures.length})</h3>
          {report.new_failures.length > 1 && <Button size="sm" onClick={() => saveCases(report.new_failures.map((c) => c.case_id))}><GitBranchPlus size={14} />Save all as regression tests</Button>}</div>
        {report.new_failures.length ? <ul className="panel divide-y divide-line/60">{report.new_failures.map((c) => <NewFailure key={c.case_id} c={c} onSave={() => saveCases([c.case_id])} />)}</ul>
          : <p className="text-sm text-muted">Nothing that passed before fails now.</p>}
      </section>
      <section><h3 className="mb-2 text-sm font-semibold">Resolved failures ({report.resolved_failures.length})</h3>
        <p className="text-sm text-muted">{report.resolved_failures.map((c) => c.case_id).join(", ") || "None"}{report.still_failing ? `. ${report.still_failing} case(s) fail in both runs.` : ""}</p></section>
    </div>
  );
}

function SavedSuites({ projectId }: { projectId: string }) {
  const regs = useRegressionCases(projectId);
  const project = useProject(projectId);
  const [model, setModel] = useState("");
  const run = useApiMutation((suite: string) => api<Experiment>("/regressions/run", { method: "POST", json: {
    project_id: projectId, suite, model: model || project.data?.models[0]?.name, evaluators: [{ type: "not_empty" }, { type: "contains" }, { type: "required_keywords" }] } }), ["experiments"]);
  const del = useApiMutation((b: { suite: string; case_id: string }) => api(`/regressions/${b.suite}/${encodeURIComponent(b.case_id)}?project_id=${projectId}`, { method: "DELETE" }), ["regressions"]);
  if (regs.isLoading) return <Loading />;
  if (regs.error) return <ErrorState error={regs.error} />;
  const suites = Object.keys(regs.data?.suites ?? {});
  if (!suites.length) return <Empty title="No saved regression cases">When a run shows a new failure, save it here so it is checked on every future run.</Empty>;
  return (
    <div className="space-y-4">
      <div className="w-64"><Field label="Model to run suites against" htmlFor="rs-model"><Select id="rs-model" value={model} onChange={(e) => setModel(e.target.value)}>
        {project.data?.models.map((m) => <option key={m.name}>{m.name}</option>)}</Select></Field></div>
      {suites.map((suite) => (
        <section key={suite} className="panel">
          <div className="flex items-center justify-between border-b border-line px-4 py-2.5"><h3 className="text-sm font-semibold">{suite} <span className="font-normal text-muted">({regs.data!.suites[suite]} cases)</span></h3>
            <Button size="sm" onClick={() => run.mutate(suite, { onSuccess: (e) => toast.success(`Running suite as ${shortId(e.id)}`), onError: toast.error })}><Play size={14} />Run suite</Button></div>
          <ul className="divide-y divide-line/60">{regs.data!.cases.filter((c) => c.suite === suite).map((c) => (
            <li key={c.id} className="flex flex-wrap items-start gap-3 px-4 py-2.5 text-sm">
              <span className="font-mono text-xs">{c.case_id}</span><span className="flex-1 text-muted">{c.reason}</span>
              {c.source_experiment_id && <Link className="text-xs text-heat hover:underline" to={`/experiments/${c.source_experiment_id}`}>Source run</Link>}
              <Button size="icon" variant="ghost" aria-label={`Remove ${c.case_id}`} onClick={() => del.mutate({ suite, case_id: c.case_id }, { onError: toast.error })}><Trash2 size={14} /></Button>
            </li>))}</ul>
        </section>))}
    </div>
  );
}

export default function Regressions() {
  const projectId = useCurrentProjectId();
  const exps = useExperiments(projectId, { status: "completed", limit: 100 });
  const items = useMemo(() => exps.data?.items ?? [], [exps.data]);
  const [baseline, setBaseline] = useState<string>();
  const [candidate, setCandidate] = useState<string>();
  useEffect(() => {
    if (items.length < 2 || candidate) return;
    // Default: newest run vs the previous run on the same dataset (a meaningful baseline).
    const ds = (e: Experiment) => e.reproducibility.dataset_name;
    const pairIdx = items.findIndex((e, i) => items.slice(i + 1).some((o) => ds(o) === ds(e)));
    const cand = items[Math.max(pairIdx, 0)];
    const earlier = items.filter((o, j) => j > items.indexOf(cand) && ds(o) === ds(cand));
    // Prefer a different configuration as the baseline: that is the comparison people ship on.
    const base = earlier.find((o) => o.model_name !== cand.model_name) ?? earlier[0] ?? items.find((o) => o.id !== cand.id)!;
    setCandidate(cand.id);
    setBaseline(base.id);
  }, [items, candidate]);
  const cmp = useCompare(projectId, baseline, candidate);
  const b = items.find((e) => e.id === baseline);
  const c = items.find((e) => e.id === candidate);
  const label = (e: Experiment) => `${e.name}, ${e.reproducibility.dataset_name} (${shortId(e.id)})`;
  if (!projectId) return <><PageHeader title="Regression Center" /><Empty title="Choose or create a project first" /></>;
  return (
    <>
      <PageHeader title="Regression Center" description="Compare a candidate run against a baseline case by case, then keep every new failure as a permanent test." />
      {exps.isLoading ? <Loading /> : items.length < 2 ? <Empty title="Two completed runs are needed to compare">Run the same dataset with two configurations, then return here.</Empty> : (
        <div className="space-y-8">
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Baseline" htmlFor="rg-base"><Select id="rg-base" value={baseline} onChange={(e) => setBaseline(e.target.value)}>{items.map((e) => <option key={e.id} value={e.id}>{label(e)}</option>)}</Select></Field>
            <Field label="Candidate" htmlFor="rg-cand"><Select id="rg-cand" value={candidate} onChange={(e) => setCandidate(e.target.value)}>{items.map((e) => <option key={e.id} value={e.id}>{label(e)}</option>)}</Select></Field>
          </div>
          {b && c && b.reproducibility.dataset_name !== c.reproducibility.dataset_name && (
            <p role="note" className="rounded border border-heat/40 p-3 text-sm">These runs used different datasets ({b.reproducibility.dataset_name} and {c.reproducibility.dataset_name}). Only cases with the same id are compared.</p>
          )}
          {baseline === candidate ? <p className="text-sm text-muted">Choose two different runs.</p>
            : cmp.error ? <ErrorState error={cmp.error} /> : cmp.isLoading || !b || !c ? <Loading label="Comparing" />
            : cmp.data && <Report report={cmp.data.regression} projectId={projectId} baseline={b} candidate={c} />}
          <section><h2 className="mb-3 text-base font-semibold">Saved regression suites</h2><SavedSuites projectId={projectId} /></section>
        </div>
      )}
    </>
  );
}
