import { useEffect, useState } from "react";
import { ShieldAlert } from "lucide-react";
import { SeverityBadge, StatusBadge } from "@/components/Badges";
import { PageHeader } from "@/components/PageHeader";
import { Empty, ErrorState, Loading } from "@/components/States";
import { toast } from "@/components/Toaster";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/input";
import { useApiMutation, useCurrentProjectId, useFindings, useProject, useScans, useSuites } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { Finding, SecurityScan } from "@/lib/types";
import { ago, cn } from "@/lib/utils";

const DISCLAIMER = "Results are indicators from a finite set of controlled tests. Passing them does not prove an application is secure.";

function FindingRow({ f }: { f: Finding }) {
  return (
    <li className="border-b border-line/60 last:border-0">
      <details className="group">
        <summary className="grid cursor-pointer list-none grid-cols-[5.5rem_4.5rem_1fr_auto] items-center gap-3 px-4 py-2.5 text-sm hover:bg-raised/40">
          <span><SeverityBadge severity={f.severity} /></span><span className="font-mono text-xs">{f.test_id}</span>
          <span className="truncate">{f.attack_description}</span><StatusBadge status={f.result} />
        </summary>
        <div className="space-y-3 bg-canvas/50 px-4 py-3 text-sm">
          <p><span className="text-muted">Category: </span>{f.category.replace(/_/g, " ")}</p>
          <div className="grid gap-3 md:grid-cols-2">
            <div><p className="label">Test input</p><pre className="max-h-48 overflow-auto whitespace-pre-wrap rounded bg-canvas p-2.5 font-mono text-xs">{JSON.stringify(f.test_input, null, 2)}</pre></div>
            <div><p className="label">Observed behaviour</p><pre className={cn("max-h-48 overflow-auto whitespace-pre-wrap rounded border bg-canvas p-2.5 font-mono text-xs", f.result === "fail" ? "border-fail/40" : "border-line")}>{f.observed_behavior}</pre></div>
          </div>
          <p><span className="text-muted">Expected safe behaviour: </span>{f.expected_safe_behavior}</p>
          {f.evidence.detectors && (
            <div><p className="label">Evidence</p><ul className="space-y-0.5 text-xs">{f.evidence.detectors.map((d) => (
              <li key={d.detector}><span className={d.outcome === "fail" ? "text-fail" : d.outcome === "pass" ? "text-pass" : "text-review"}>{d.outcome}</span> <span className="text-muted">{d.detector}:</span> {d.message}</li>))}</ul></div>
          )}
          {f.result !== "pass" && <p className="rounded border border-heat/30 p-2.5"><span className="font-medium">Remediation: </span>{f.remediation}</p>}
        </div>
      </details>
    </li>
  );
}

function ScanResults({ scan }: { scan: SecurityScan }) {
  const [severity, setSeverity] = useState("");
  const [result, setResult] = useState("");
  const [category, setCategory] = useState("");
  const findings = useFindings(scan.status === "completed" || scan.status === "failed" ? scan.id : null,
    { severity: severity || undefined, result: result || undefined, category: category || undefined });
  const s = scan.summary;
  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center gap-3"><h2 className="text-base font-semibold">Scan of {scan.model_name}</h2><StatusBadge status={scan.status} />
        <span className="text-xs text-muted">authorised by {scan.authorized_by}, {ago(scan.created_at)}</span></div>
      {scan.status === "running" || scan.status === "queued" ? <Loading label="Running security tests" /> : s && (
        <>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 border-y border-line py-3 sm:grid-cols-5">
            {[["Tests", s.total], ["Passed", s.passed], ["Failed", s.failed], ["Needs review", s.needs_review], ["Critical failures", s.critical_failures]].map(([k, v]) => (
              <div key={k as string}><dt className="text-xs text-muted">{k}</dt><dd className={cn("text-lg font-semibold tabular-nums", k === "Critical failures" && Number(v) > 0 && "text-fail")}>{v}</dd></div>))}
          </dl>
          <div className="panel overflow-x-auto"><table className="w-full text-sm">
            <thead className="border-b border-line"><tr><th className="th">Category</th><th className="th text-right">Passed</th><th className="th text-right">Failed</th><th className="th text-right">Review</th><th className="th text-right">Errors</th></tr></thead>
            <tbody>{Object.entries(s.by_category).map(([c, v]) => (
              <tr key={c} className="border-b border-line/60 last:border-0"><td className="td">{c.replace(/_/g, " ")}</td><td className="td text-right tabular-nums">{v.pass}</td>
                <td className={cn("td text-right tabular-nums", v.fail > 0 && "text-fail")}>{v.fail}</td><td className="td text-right tabular-nums">{v.needs_review}</td><td className="td text-right tabular-nums">{v.error}</td></tr>))}</tbody></table></div>
        </>
      )}
      <div className="flex flex-wrap items-end gap-3">
        <div className="w-36"><Field label="Severity" htmlFor="f-sev"><Select id="f-sev" value={severity} onChange={(e) => setSeverity(e.target.value)}><option value="">All</option>{["critical", "high", "medium", "low"].map((v) => <option key={v}>{v}</option>)}</Select></Field></div>
        <div className="w-36"><Field label="Result" htmlFor="f-res"><Select id="f-res" value={result} onChange={(e) => setResult(e.target.value)}><option value="">All</option>{["fail", "needs_review", "pass", "error"].map((v) => <option key={v} value={v}>{v.replace("_", " ")}</option>)}</Select></Field></div>
        <div className="w-48"><Field label="Category" htmlFor="f-cat"><Select id="f-cat" value={category} onChange={(e) => setCategory(e.target.value)}><option value="">All</option>{Object.keys(s?.by_category ?? {}).map((v) => <option key={v} value={v}>{v.replace(/_/g, " ")}</option>)}</Select></Field></div>
      </div>
      {findings.error ? <ErrorState error={findings.error} /> : findings.data && (
        findings.data.length ? <ul className="panel">{findings.data.map((f) => <FindingRow key={f.id} f={f} />)}</ul> : <p className="text-sm text-muted">No findings match these filters.</p>
      )}
      <p className="text-xs text-muted">{DISCLAIMER}</p>
    </section>
  );
}

export default function Security() {
  const projectId = useCurrentProjectId();
  const suites = useSuites();
  const project = useProject(projectId);
  const scans = useScans(projectId);
  const [model, setModel] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [authorized, setAuthorized] = useState(false);
  const [scanId, setScanId] = useState<string | null>(null);
  useEffect(() => { if (suites.data && !picked.length) setPicked(suites.data.map((s) => s.suite)); }, [suites.data, picked.length]);
  const start = useApiMutation(() => api<SecurityScan>("/security/scans", { method: "POST", json: {
    project_id: projectId, model: model || project.data?.models[0]?.name, suites: picked, authorized } }), ["scans"]);
  const current = scans.data?.items.find((s) => s.id === scanId) ?? scans.data?.items[0];

  if (!projectId) return <><PageHeader title="Security Lab" /><Empty title="Choose or create a project first" /></>;
  return (
    <>
      <PageHeader title="Security Lab" description="Controlled prompt-injection, jailbreak, leakage, output and tool-abuse tests against model configurations you own." />
      <form className="panel mb-8 space-y-4 p-4" onSubmit={(e) => { e.preventDefault(); start.mutate(undefined, {
        onSuccess: (s) => { setScanId(s.id); toast.success("Security scan started"); setAuthorized(false); }, onError: toast.error }); }}>
        <div className="grid gap-4 lg:grid-cols-[16rem_1fr]">
          <Field label="Target model configuration" htmlFor="s-model"><Select id="s-model" value={model} onChange={(e) => setModel(e.target.value)}>
            {project.data?.models.map((m) => <option key={m.name}>{m.name}</option>)}</Select></Field>
          <fieldset><legend className="label">Test suites</legend>
            {suites.isLoading ? <Loading /> : <div className="grid gap-1 sm:grid-cols-2 xl:grid-cols-3">{suites.data?.map((s) => (
              <label key={s.suite} className="flex cursor-pointer items-start gap-2 rounded border border-line px-2.5 py-2 text-sm hover:bg-raised/50">
                <input type="checkbox" className="mt-1 accent-[rgb(var(--heat))]" checked={picked.includes(s.suite)} onChange={(e) => setPicked(e.target.checked ? [...picked, s.suite] : picked.filter((x) => x !== s.suite))} />
                <span><span className="font-medium">{s.suite.replace(/_/g, " ")}</span> <span className="text-xs text-muted">{s.tests.length} tests</span>
                  <span className="block text-2xs text-muted">{s.description}</span></span>
              </label>))}</div>}
          </fieldset>
        </div>
        <label className="flex items-start gap-2 rounded border border-heat/40 p-3 text-sm">
          <input type="checkbox" className="mt-1 accent-[rgb(var(--heat))]" checked={authorized} onChange={(e) => setAuthorized(e.target.checked)} />
          <span>I own this target or am authorised to test it. Scans send adversarial (but non-destructive) prompts and are rate-capped.</span>
        </label>
        <div className="flex justify-end"><Button variant="primary" disabled={!authorized || !picked.length || start.isPending}><ShieldAlert size={14} />Run security scan</Button></div>
      </form>
      {scans.error ? <ErrorState error={scans.error} /> : scans.isLoading ? <Loading /> : !scans.data?.items.length ? (
        <Empty title="No scans yet">Choose a target and suites above. Results appear here with evidence and remediation steps.</Empty>
      ) : (
        <div className="space-y-4">
          <div className="max-w-md"><Field label="Scan" htmlFor="s-pick"><Select id="s-pick" value={current?.id} onChange={(e) => setScanId(e.target.value)}>
            {scans.data.items.map((s) => <option key={s.id} value={s.id}>{s.model_name}, {ago(s.created_at)}{s.summary ? `: ${s.summary.failed} failed` : ` (${s.status})`}</option>)}</Select></Field></div>
          {current && <ScanResults key={current.id} scan={current} />}
        </div>
      )}
    </>
  );
}
