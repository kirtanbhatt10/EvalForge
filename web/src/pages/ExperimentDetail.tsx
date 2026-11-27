import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Ban, GitBranchPlus, RefreshCw, RotateCcw } from "lucide-react";
import { GateBadge, StatusBadge } from "@/components/Badges";
import { CaseDetail } from "@/components/CaseDetail";
import { MetricTable } from "@/components/MetricTable";
import { Pager } from "@/components/Pager";
import { Code, ErrorState, Loading } from "@/components/States";
import { toast } from "@/components/Toaster";
import { VerdictLegend, VerdictStrip } from "@/components/VerdictStrip";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select } from "@/components/ui/input";
import { useApiMutation, useExperiment, useResults, useVerdicts } from "@/hooks/queries";
import { api, qs } from "@/lib/api";
import type { CaseResult, Experiment } from "@/lib/types";
import { ago, download, ms, pct, shortId, usd } from "@/lib/utils";

export default function ExperimentDetail() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const exp = useExperiment(id);
  const verdicts = useVerdicts(id, exp.data?.status === "completed" || exp.data?.status === "cancelled");
  const [status, setStatus] = useState("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const results = useResults(id, { status: status || undefined, search: search || undefined, offset });
  const [open, setOpen] = useState<CaseResult | null>(null);
  const focus = params.get("case");
  useEffect(() => {
    if (!focus || !id) return;
    api<{ items: CaseResult[] }>(`/experiments/${id}/results${qs({ search: focus, limit: 5 })}`)
      .then((p) => setOpen(p.items.find((r) => r.case_id === focus) ?? null)).catch(() => undefined);
  }, [focus, id]);

  const inv = ["experiment", "results", "verdicts", "experiments", "regressions"];
  const cancel = useApiMutation(() => api(`/experiments/${id}/cancel`, { method: "POST" }), inv);
  const retry = useApiMutation(() => api(`/experiments/${id}/retry-failed`, { method: "POST" }), inv);
  const reproduce = useApiMutation(() => api<Experiment>(`/experiments/${id}/reproduce`, { method: "POST" }), ["experiments"]);
  const save = useApiMutation(() => api<unknown[]>("/regressions", { method: "POST", json: { project_id: exp.data?.project_id, experiment_id: id, suite: "default" } }), ["regressions"]);
  const review = useApiMutation((b: { case_id: string; status: string }) => api<CaseResult>(`/experiments/${id}/results/${encodeURIComponent(b.case_id)}/review`, { method: "POST", json: { status: b.status } }), inv);

  if (exp.isLoading) return <Loading />;
  if (exp.error) return <ErrorState error={exp.error} />;
  const e = exp.data!;
  const s = e.summary;
  const rec = e.reproducibility;
  const active = e.status === "running" || e.status === "queued";

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <Link to="/experiments" className="text-xs text-muted hover:text-ink">Experiments</Link>
          <h1 className="mt-1 text-xl font-semibold tracking-tight">{e.name}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-muted">
            <StatusBadge status={e.status} /><GateBadge passed={e.gate_passed} />
            <span>model <span className="text-ink">{e.model_name}</span></span>
            <span>dataset <span className="text-ink">{rec.dataset_name} v{rec.dataset_version}</span></span>
            <span>{ago(e.created_at)}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {active && <Button size="sm" variant="danger" onClick={() => cancel.mutate(undefined, { onSuccess: () => toast.success("Cancelling run"), onError: toast.error })}><Ban size={14} />Cancel run</Button>}
          {!active && <Button size="sm" disabled={!s || !(s.failed + s.errored)} onClick={() => retry.mutate(undefined, { onSuccess: () => toast.success("Retrying failed cases"), onError: toast.error })}><RefreshCw size={14} />Retry failed</Button>}
          {!active && <Button size="sm" onClick={() => reproduce.mutate(undefined, { onSuccess: (n) => toast.success(`Reproducing as ${shortId(n.id)}`), onError: toast.error })}><RotateCcw size={14} />Reproduce</Button>}
          {!active && <Button size="sm" disabled={!s || !(s.failed + s.errored)} onClick={() => save.mutate(undefined, { onSuccess: (r) => toast.success(`Saved ${r.length} failing case(s) as regression tests`), onError: toast.error })}><GitBranchPlus size={14} />Save failures as regressions</Button>}
          <Select aria-label="Export format" className="h-7 w-auto text-xs" defaultValue="" onChange={async (ev) => {
            const fmt = ev.target.value; ev.target.value = "";
            if (!fmt) return;
            try { const body = await api<string | object>(`/experiments/${id}/export${qs({ format: fmt })}`);
              download(`evalforge-${shortId(id)}.${fmt === "markdown" ? "md" : fmt}`, typeof body === "string" ? body : JSON.stringify(body, null, 2));
            } catch (err) { toast.error(err); }
          }}><option value="">Export…</option><option value="markdown">Markdown</option><option value="json">JSON</option><option value="html">HTML</option></Select>
        </div>
      </div>

      {active && (
        <div aria-live="polite">
          <div className="h-2 overflow-hidden rounded bg-raised"><div className="h-full bg-heat transition-all" style={{ width: `${e.progress * 100}%` }} /></div>
          <p className="mt-1 text-xs text-muted">{e.completed_cases} of {e.total_cases} cases evaluated</p>
        </div>
      )}
      {e.error && <ErrorState error={new Error(e.error)} />}

      {verdicts.data && verdicts.data.length > 0 && (
        <section className="panel p-4">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><h2 className="text-sm font-semibold">Case verdicts</h2><VerdictLegend /></div>
          <VerdictStrip results={verdicts.data} experimentId={e.id} />
        </section>
      )}

      {s && (
        <>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-4 border-y border-line py-4 sm:grid-cols-3 lg:grid-cols-6">
            {[["Pass rate", pct(s.pass_rate)], ["Passed", `${s.passed} of ${s.total_cases}`], ["Failed or errored", s.failed + s.errored],
              ["Needs review", s.needs_review], ["Latency p50 / p95", `${ms(s.latency_p50_ms)} / ${ms(s.latency_p95_ms)}`],
              ["Estimated cost", `${usd(s.total_cost_usd)}${s.judge_cost_usd ? ` (judge ${usd(s.judge_cost_usd)})` : ""}`]].map(([k, v]) => (
              <div key={k as string}><dt className="text-xs text-muted">{k}</dt><dd className="mt-0.5 font-semibold tabular-nums">{v}</dd></div>))}
          </dl>
          <MetricTable summary={s} />
        </>
      )}

      {e.gate_result && (
        <section className="panel p-4"><h2 className="mb-2 text-sm font-semibold">Quality gates</h2>
          <ul className="space-y-1 text-sm">{e.gate_result.checks.map((c) => (
            <li key={c.gate} className={c.passed ? "text-pass" : "text-fail"}>{c.passed ? "Passed" : "Failed"}: <span className="text-ink">{c.message}</span></li>))}</ul></section>
      )}

      <section>
        <div className="mb-3 flex flex-wrap items-end gap-3">
          <h2 className="mr-auto text-sm font-semibold">Test cases</h2>
          <div className="w-40"><Field label="Result" htmlFor="res-st"><Select id="res-st" value={status} onChange={(ev) => { setStatus(ev.target.value); setOffset(0); }}>
            <option value="">All</option><option value="fail">Failed</option><option value="error">Errored</option><option value="needs_review">Needs review</option><option value="pass">Passed</option></Select></Field></div>
          <div className="w-56"><Field label="Search" htmlFor="res-q"><Input id="res-q" value={search} placeholder="Case id or output" onChange={(ev) => { setSearch(ev.target.value); setOffset(0); }} /></Field></div>
        </div>
        {results.error ? <ErrorState error={results.error} /> : !results.data ? <Loading /> : (
          <div className="panel overflow-x-auto">
            <table className="w-full">
              <thead className="border-b border-line"><tr><th className="th">Case</th><th className="th">Result</th><th className="th">Output</th><th className="th">Failed metrics</th><th className="th text-right">Latency</th></tr></thead>
              <tbody>{results.data.items.map((r) => (
                <tr key={r.case_id} className="cursor-pointer border-b border-line/60 last:border-0 hover:bg-raised/40" onClick={() => setOpen(r)}>
                  <td className="td font-mono text-xs"><button className="hover:text-heat" onClick={() => setOpen(r)}>{r.case_id}</button></td>
                  <td className="td"><StatusBadge status={r.status} /></td>
                  <td className="td max-w-md truncate font-mono text-xs text-muted">{r.output ?? r.error ?? "—"}</td>
                  <td className="td text-xs text-fail">{r.metrics.filter((m) => m.status === "fail" || m.status === "error").map((m) => m.name).join(", ")}</td>
                  <td className="td text-right tabular-nums text-muted">{ms(r.latency_ms)}</td>
                </tr>))}
                {!results.data.items.length && <tr><td colSpan={5} className="td py-8 text-center text-muted">{active ? "Results appear here as cases finish." : "No cases match these filters."}</td></tr>}
              </tbody>
            </table>
            <Pager offset={offset} limit={25} total={results.data.total} onChange={setOffset} />
          </div>
        )}
      </section>

      <details className="panel p-4 text-sm">
        <summary className="cursor-pointer font-semibold">Reproducibility record</summary>
        <p className="mt-2 text-muted">
          {rec.reproducibility === "exact"
            ? "Exact: deterministic provider and evaluators, so re-running should give identical results."
            : "Best effort: model outputs may vary between runs even with identical configuration."}
          {" "}EvalForge {rec.evalforge_version}, dataset hash <Code>{shortId(rec.dataset_hash)}</Code>.
        </p>
        <pre className="mt-3 max-h-80 overflow-auto rounded bg-canvas p-3 font-mono text-xs">{JSON.stringify(rec, null, 2)}</pre>
      </details>

      <Dialog open={!!open} onOpenChange={(o) => { if (!o) { setOpen(null); if (focus) setParams({}); } }} title={open?.case_id ?? ""} wide>
        {open && <CaseDetail result={open} onReview={(st) => review.mutate({ case_id: open.case_id, status: st }, {
          onSuccess: (r) => { setOpen(r); toast.success(`Marked ${r.case_id} as ${st === "pass" ? "passed" : "failed"}`); }, onError: toast.error })} />}
      </Dialog>
    </div>
  );
}
