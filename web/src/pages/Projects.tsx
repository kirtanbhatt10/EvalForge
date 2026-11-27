import { useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { PageHeader } from "@/components/PageHeader";
import { Code, Empty, ErrorState, Loading } from "@/components/States";
import { toast } from "@/components/Toaster";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { useApiMutation, useCurrentProjectId, useDatasets, useExperiments, useMeta, useProject, useProjects, useRegressionCases, useScans } from "@/hooks/queries";
import { api } from "@/lib/api";
import type { Project } from "@/lib/types";
import { ago, pct } from "@/lib/utils";
import { useAppStore } from "@/stores/app";

function CreateProject({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const setProject = useAppStore((s) => s.setProject);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const create = useApiMutation((body: object) => api<Project>("/projects", { method: "POST", json: body }), ["projects"]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title="Create project" description="Projects keep datasets, runs and findings separate.">
      <form className="space-y-4" onSubmit={(e) => {
        e.preventDefault();
        create.mutate({ name, description }, {
          onSuccess: (p) => { setProject(p.id); toast.success(`Created ${p.name}`); onOpenChange(false); setName(""); },
          onError: toast.error,
        });
      }}>
        <Field label="Name" htmlFor="p-name"><Input id="p-name" required value={name} onChange={(e) => setName(e.target.value)} /></Field>
        <Field label="Description" htmlFor="p-desc"><Input id="p-desc" value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
        <div className="flex justify-end"><Button variant="primary" disabled={!name || create.isPending}>Create project</Button></div>
      </form>
    </Dialog>
  );
}

function ProviderForm({ projectId, onDone }: { projectId: string; onDone: () => void }) {
  const meta = useMeta();
  const [form, setForm] = useState({ name: "", type: "mock", base_url: "", api_key_env: "", options: "{}" });
  const save = useApiMutation(() => api(`/projects/${projectId}/providers/${encodeURIComponent(form.name)}`, {
    method: "PUT", json: { name: form.name, type: form.type, base_url: form.base_url || null,
      api_key_env: form.api_key_env || null, options: JSON.parse(form.options || "{}") },
  }), ["project"]);
  return (
    <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: () => { toast.success("Provider saved"); onDone(); }, onError: toast.error }); }}>
      <Field label="Name" htmlFor="pv-name"><Input id="pv-name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
      <Field label="Type" htmlFor="pv-type">
        <Select id="pv-type" value={form.type} onChange={(e) => setForm({ ...form, type: e.target.value })}>
          {(meta.data?.provider_types ?? ["mock"]).map((t) => <option key={t}>{t}</option>)}
        </Select>
      </Field>
      <Field label="Base URL (optional)" htmlFor="pv-url"><Input id="pv-url" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} /></Field>
      <Field label="API key environment variable" htmlFor="pv-env" hint="The variable's name, such as OPENAI_API_KEY. Keys are never stored or shown here.">
        <Input id="pv-env" value={form.api_key_env} placeholder="OPENAI_API_KEY" onChange={(e) => setForm({ ...form, api_key_env: e.target.value })} />
      </Field>
      <div className="sm:col-span-2"><Field label="Options (JSON)" htmlFor="pv-opt"><Textarea id="pv-opt" value={form.options} onChange={(e) => setForm({ ...form, options: e.target.value })} /></Field></div>
      <div className="sm:col-span-2 flex justify-end"><Button variant="primary" disabled={!form.name || save.isPending}>Save provider</Button></div>
    </form>
  );
}

function ModelForm({ projectId, providers, onDone }: { projectId: string; providers: string[]; onDone: () => void }) {
  const [form, setForm] = useState({ name: "", provider: providers[0] ?? "", model: "", system_prompt: "", temperature: "0" });
  const save = useApiMutation(() => api(`/projects/${projectId}/models/${encodeURIComponent(form.name)}`, {
    method: "PUT", json: { name: form.name, provider: form.provider, model: form.model,
      system_prompt: form.system_prompt || null, temperature: form.temperature === "" ? null : Number(form.temperature) },
  }), ["project"]);
  return (
    <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(undefined, { onSuccess: () => { toast.success("Model configuration saved"); onDone(); }, onError: toast.error }); }}>
      <Field label="Configuration name" htmlFor="m-name"><Input id="m-name" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
      <Field label="Provider" htmlFor="m-prov"><Select id="m-prov" value={form.provider} onChange={(e) => setForm({ ...form, provider: e.target.value })}>{providers.map((p) => <option key={p}>{p}</option>)}</Select></Field>
      <Field label="Model id" htmlFor="m-model"><Input id="m-model" required value={form.model} onChange={(e) => setForm({ ...form, model: e.target.value })} /></Field>
      <Field label="Temperature" htmlFor="m-temp"><Input id="m-temp" type="number" step="0.1" min="0" max="2" value={form.temperature} onChange={(e) => setForm({ ...form, temperature: e.target.value })} /></Field>
      <div className="sm:col-span-2"><Field label="System prompt" htmlFor="m-sys"><Textarea id="m-sys" className="font-sans text-sm" value={form.system_prompt} onChange={(e) => setForm({ ...form, system_prompt: e.target.value })} /></Field></div>
      <div className="sm:col-span-2 flex justify-end"><Button variant="primary" disabled={!form.name || !form.model || save.isPending}>Save configuration</Button></div>
    </form>
  );
}

function ProjectDetail({ id }: { id: string }) {
  const project = useProject(id);
  const datasets = useDatasets(id);
  const exps = useExperiments(id, { limit: 5 });
  const regs = useRegressionCases(id);
  const scans = useScans(id);
  const [dialog, setDialog] = useState<"provider" | "model" | null>(null);
  const delProvider = useApiMutation((name: string) => api(`/projects/${id}/providers/${name}`, { method: "DELETE" }), ["project"]);
  if (project.isLoading) return <Loading />;
  if (project.error) return <ErrorState error={project.error} />;
  const p = project.data!;
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold">{p.name}</h2>
        <p className="text-sm text-muted">{p.description || "No description"} · {p.environment} · created {ago(p.created_at)}</p>
      </div>
      <section className="panel">
        <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
          <h3 className="text-sm font-semibold">Provider connections</h3>
          <Button size="sm" onClick={() => setDialog("provider")}><Plus size={14} />Add provider</Button>
        </div>
        <table className="w-full"><tbody>
          {p.providers.map((pv) => (
            <tr key={pv.id} className="border-b border-line/60 last:border-0">
              <td className="td font-medium">{pv.name}</td><td className="td text-muted">{pv.type}</td>
              <td className="td text-xs text-muted">{pv.api_key_env ? <>key from <Code>{pv.api_key_env}</Code> {pv.api_key_configured ? <span className="text-pass">set</span> : <span className="text-fail">not set</span>}</> : "no key needed"}</td>
              <td className="td text-right"><Button size="icon" variant="ghost" aria-label={`Remove ${pv.name}`} onClick={() => delProvider.mutate(pv.name, { onError: toast.error })}><Trash2 size={14} /></Button></td>
            </tr>
          ))}
        </tbody></table>
      </section>
      <section className="panel">
        <div className="flex items-center justify-between border-b border-line px-4 py-2.5">
          <h3 className="text-sm font-semibold">Model configurations</h3>
          <Button size="sm" disabled={!p.providers.length} onClick={() => setDialog("model")}><Plus size={14} />Add configuration</Button>
        </div>
        <table className="w-full"><thead className="border-b border-line"><tr><th className="th">Name</th><th className="th">Provider</th><th className="th">Model</th><th className="th">Prompt</th><th className="th">Temp.</th></tr></thead>
          <tbody>{p.models.map((m) => (
            <tr key={m.name} className="border-b border-line/60 last:border-0">
              <td className="td font-medium">{m.name}</td><td className="td text-muted">{m.provider}</td>
              <td className="td font-mono text-xs">{m.model}</td>
              <td className="td max-w-md truncate text-xs text-muted" title={m.system_prompt ?? ""}>{m.prompt_version ? `${m.prompt_version}: ` : ""}{m.system_prompt ?? "—"}</td>
              <td className="td tabular-nums">{m.temperature ?? "—"}</td>
            </tr>))}
          </tbody></table>
      </section>
      <div className="grid gap-4 md:grid-cols-2">
        <section className="panel p-4"><h3 className="mb-2 text-sm font-semibold">Datasets</h3>
          <ul className="space-y-1 text-sm">{datasets.data?.map((d) => <li key={d.id} className="flex justify-between"><span>{d.name}</span><span className="text-muted">v{d.latest_version} · {d.case_count} cases</span></li>)}</ul></section>
        <section className="panel p-4"><h3 className="mb-2 text-sm font-semibold">Recent experiments</h3>
          <ul className="space-y-1 text-sm">{exps.data?.items.map((e) => <li key={e.id} className="flex justify-between gap-2"><span className="truncate">{e.name}</span><span className="text-muted">{pct(e.summary?.pass_rate)}</span></li>)}</ul></section>
        <section className="panel p-4"><h3 className="mb-2 text-sm font-semibold">Regression suites</h3>
          <ul className="space-y-1 text-sm">{Object.entries(regs.data?.suites ?? {}).map(([s, n]) => <li key={s} className="flex justify-between"><span>{s}</span><span className="text-muted">{n} cases</span></li>)}</ul></section>
        <section className="panel p-4"><h3 className="mb-2 text-sm font-semibold">Security results</h3>
          <ul className="space-y-1 text-sm">{scans.data?.items.slice(0, 5).map((s) => <li key={s.id} className="flex justify-between"><span>{s.model_name}</span><span className={s.summary?.failed ? "text-fail" : "text-pass"}>{s.summary ? `${s.summary.failed} failed of ${s.summary.total}` : s.status}</span></li>)}</ul></section>
      </div>
      <Dialog open={dialog === "provider"} onOpenChange={(o) => setDialog(o ? "provider" : null)} title="Add provider" wide><ProviderForm projectId={id} onDone={() => setDialog(null)} /></Dialog>
      <Dialog open={dialog === "model"} onOpenChange={(o) => setDialog(o ? "model" : null)} title="Add model configuration" wide><ModelForm projectId={id} providers={p.providers.map((x) => x.name)} onDone={() => setDialog(null)} /></Dialog>
    </div>
  );
}

export default function Projects() {
  const projects = useProjects();
  const projectId = useCurrentProjectId();
  const setProject = useAppStore((s) => s.setProject);
  const [open, setOpen] = useState(false);
  return (
    <>
      <PageHeader title="Projects" description="Each project isolates its own providers, datasets, runs and findings."
        actions={<Button variant="primary" onClick={() => setOpen(true)}><Plus size={15} />Create project</Button>} />
      {projects.isLoading ? <Loading /> : projects.error ? <ErrorState error={projects.error} /> : !projects.data?.length ? (
        <Empty title="No projects yet">Create one here or run <Code>evalforge init</Code> in your repository.</Empty>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[16rem_minmax(0,1fr)]">
          <ul className="space-y-1" aria-label="Projects">
            {projects.data.map((p) => (
              <li key={p.id}><button onClick={() => setProject(p.id)} aria-current={p.id === projectId}
                className={`w-full rounded px-3 py-2 text-left text-sm ${p.id === projectId ? "bg-raised" : "hover:bg-raised/60"}`}>
                <span className="block font-medium">{p.name}</span><span className="text-xs text-muted">{p.slug} · {p.environment}</span>
              </button></li>
            ))}
          </ul>
          {projectId && <ProjectDetail id={projectId} />}
        </div>
      )}
      <CreateProject open={open} onOpenChange={setOpen} />
    </>
  );
}
