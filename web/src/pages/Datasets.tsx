import { useEffect, useState } from "react";
import { Copy, Download, Plus, Trash2, Upload } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Field, Input, Select, Textarea } from "@/components/ui/input";
import { PageHeader } from "@/components/PageHeader";
import { Pager } from "@/components/Pager";
import { Code, Empty, ErrorState, Loading } from "@/components/States";
import { toast } from "@/components/Toaster";
import { useApiMutation, useCurrentProjectId, useDatasetCases, useDatasetVersions, useDatasets } from "@/hooks/queries";
import { api, ApiError, qs } from "@/lib/api";
import type { Dataset, TestCase } from "@/lib/types";
import { ago, download, shortId } from "@/lib/utils";

function preview(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "string") return v;
  if (typeof v === "object" && v && "prompt" in v) return String((v as { prompt: unknown }).prompt);
  return JSON.stringify(v);
}

function errorList(e: unknown): string[] {
  return e instanceof ApiError && Array.isArray(e.details) ? (e.details as unknown[]).map((d) => (typeof d === "string" ? d : JSON.stringify(d))) : [];
}

function ImportDialog({ open, onOpenChange, dataset, projectId }: { open: boolean; onOpenChange: (o: boolean) => void; dataset: Dataset | null; projectId: string }) {
  const [name, setName] = useState("");
  const [content, setContent] = useState("");
  const [format, setFormat] = useState<"jsonl" | "json">("jsonl");
  const [errors, setErrors] = useState<string[]>([]);
  const run = useApiMutation(async () => {
    if (dataset) return api(`/datasets/${dataset.id}/import`, { method: "POST", json: { format, content } });
    const cases = format === "jsonl" ? content.split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l)) : JSON.parse(content);
    return api("/datasets", { method: "POST", json: { project_id: projectId, name, cases: Array.isArray(cases) ? cases : cases.cases } });
  }, ["datasets", "dataset-versions", "dataset-cases"]);
  return (
    <Dialog open={open} onOpenChange={onOpenChange} wide title={dataset ? `Import a new version of ${dataset.name}` : "Create dataset"}
      description="Paste JSON or JSONL, or choose a file. Content is validated and stored as data; it is never executed.">
      <form className="space-y-4" onSubmit={(e) => {
        e.preventDefault(); setErrors([]);
        run.mutate(undefined, {
          onSuccess: () => { toast.success(dataset ? "New version imported" : "Dataset created"); onOpenChange(false); setContent(""); },
          onError: (err) => { setErrors(errorList(err)); toast.error(err instanceof SyntaxError ? `Invalid ${format.toUpperCase()}: ${err.message}` : err); },
        });
      }}>
        <div className="grid gap-3 sm:grid-cols-3">
          {!dataset && <Field label="Name" htmlFor="ds-name"><Input id="ds-name" required value={name} onChange={(e) => setName(e.target.value)} /></Field>}
          <Field label="Format" htmlFor="ds-fmt"><Select id="ds-fmt" value={format} onChange={(e) => setFormat(e.target.value as "json" | "jsonl")}><option value="jsonl">JSONL</option><option value="json">JSON</option></Select></Field>
          <Field label="File" htmlFor="ds-file"><input id="ds-file" type="file" accept=".json,.jsonl" className="text-xs text-muted file:mr-2 file:rounded file:border file:border-line file:bg-raised file:px-2 file:py-1 file:text-ink"
            onChange={async (e) => { const f = e.target.files?.[0]; if (f) { setContent(await f.text()); setFormat(f.name.endsWith(".json") ? "json" : "jsonl"); if (!name) setName(f.name.replace(/\.jsonl?$/, "")); } }} /></Field>
        </div>
        <Textarea aria-label="Dataset content" rows={10} value={content} onChange={(e) => setContent(e.target.value)}
          placeholder={'{"id": "case_1", "input": {"prompt": "Explain what an API is."}, "expected_output": "...", "tags": ["basics"]}'} />
        {errors.length > 0 && (
          <ul role="alert" className="max-h-40 overflow-y-auto rounded border border-fail/40 p-3 text-xs text-fail">{errors.map((e) => <li key={e}>{e}</li>)}</ul>
        )}
        <div className="flex justify-end"><Button variant="primary" disabled={!content || run.isPending}>{dataset ? "Import version" : "Create dataset"}</Button></div>
      </form>
    </Dialog>
  );
}

function AddCase({ dataset, onDone }: { dataset: Dataset; onDone: () => void }) {
  const [form, setForm] = useState({ id: "", prompt: "", expected: "", tags: "" });
  const add = useApiMutation(async () => {
    const existing = await api<string>(`/datasets/${dataset.id}/export${qs({ format: "json" })}`);
    const cases = (typeof existing === "string" ? JSON.parse(existing) : existing) as TestCase[];
    cases.push({ id: form.id, input: { prompt: form.prompt }, expected_output: form.expected || null, context: [], metadata: {},
      tags: form.tags.split(",").map((t) => t.trim()).filter(Boolean) });
    return api(`/datasets/${dataset.id}/versions`, { method: "POST", json: { cases, note: `added ${form.id}` } });
  }, ["datasets", "dataset-versions", "dataset-cases"]);
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); add.mutate(undefined, { onSuccess: () => { toast.success(`Added ${form.id} as a new version`); onDone(); }, onError: toast.error }); }}>
      <Field label="Case id" htmlFor="c-id"><Input id="c-id" required value={form.id} onChange={(e) => setForm({ ...form, id: e.target.value })} /></Field>
      <Field label="Prompt" htmlFor="c-p"><Textarea id="c-p" className="font-sans text-sm" required value={form.prompt} onChange={(e) => setForm({ ...form, prompt: e.target.value })} /></Field>
      <Field label="Expected output" htmlFor="c-e"><Textarea id="c-e" className="font-sans text-sm" value={form.expected} onChange={(e) => setForm({ ...form, expected: e.target.value })} /></Field>
      <Field label="Tags" htmlFor="c-t" hint="Comma-separated"><Input id="c-t" value={form.tags} onChange={(e) => setForm({ ...form, tags: e.target.value })} /></Field>
      <div className="flex justify-end"><Button variant="primary" disabled={add.isPending}>Add case</Button></div>
    </form>
  );
}

function DatasetPanel({ dataset }: { dataset: Dataset }) {
  const [version, setVersion] = useState<number | undefined>();
  const [search, setSearch] = useState("");
  const [tag, setTag] = useState("");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<TestCase | null>(null);
  const [dialog, setDialog] = useState<"import" | "add" | "dup" | null>(null);
  const [dupName, setDupName] = useState("");
  const versions = useDatasetVersions(dataset.id);
  const cases = useDatasetCases(dataset.id, { version, offset, search: search || undefined, tag: tag || undefined });
  const del = useApiMutation(() => api(`/datasets/${dataset.id}`, { method: "DELETE" }), ["datasets"]);
  const dup = useApiMutation(() => api(`/datasets/${dataset.id}/duplicate`, { method: "POST", json: { name: dupName } }), ["datasets"]);
  useEffect(() => { setOffset(0); }, [search, tag, version]);
  useEffect(() => { setVersion(undefined); }, [dataset.id]);
  const tags = Array.from(new Set(cases.data?.items.flatMap((c) => c.tags) ?? []));

  return (
    <div className="min-w-0 space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">{dataset.name}</h2>
          <p className="text-sm text-muted">{dataset.description || `${dataset.kind} dataset`}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" onClick={() => setDialog("add")}><Plus size={14} />Add case</Button>
          <Button size="sm" onClick={() => setDialog("import")}><Upload size={14} />Import version</Button>
          <Button size="sm" onClick={async () => { try { download(`${dataset.name}.jsonl`, await api<string>(`/datasets/${dataset.id}/export${qs({ version })}`)); } catch (e) { toast.error(e); } }}><Download size={14} />Export</Button>
          <Button size="sm" onClick={() => { setDupName(`${dataset.name}-copy`); setDialog("dup"); }}><Copy size={14} />Duplicate</Button>
          <Button size="sm" variant="danger" onClick={() => { if (window.confirm(`Delete dataset "${dataset.name}" and all its versions? Experiments keep their results.`)) del.mutate(undefined, { onSuccess: () => toast.success("Dataset deleted"), onError: toast.error }); }}><Trash2 size={14} />Delete</Button>
        </div>
      </div>

      <div className="flex flex-wrap items-end gap-3">
        <div className="w-40"><Field label="Version" htmlFor="v-sel">
          <Select id="v-sel" value={version ?? ""} onChange={(e) => setVersion(e.target.value ? Number(e.target.value) : undefined)}>
            <option value="">Latest (v{dataset.latest_version})</option>
            {versions.data?.map((v) => <option key={v.id} value={v.version}>v{v.version}: {v.case_count} cases</option>)}
          </Select></Field></div>
        <div className="min-w-48 flex-1"><Field label="Search" htmlFor="c-search"><Input id="c-search" value={search} placeholder="Id, prompt or expected output" onChange={(e) => setSearch(e.target.value)} /></Field></div>
        <div className="w-40"><Field label="Tag" htmlFor="c-tag"><Select id="c-tag" value={tag} onChange={(e) => setTag(e.target.value)}><option value="">All tags</option>{tags.map((t) => <option key={t}>{t}</option>)}</Select></Field></div>
      </div>

      {cases.error ? <ErrorState error={cases.error} /> : !cases.data ? <Loading /> : (
        <div className="panel overflow-x-auto">
          <table className="w-full">
            <thead className="border-b border-line"><tr><th className="th">Case</th><th className="th">Input</th><th className="th">Expected</th><th className="th">Tags</th></tr></thead>
            <tbody>
              {cases.data.items.map((c) => (
                <tr key={c.id} className="cursor-pointer border-b border-line/60 last:border-0 hover:bg-raised/50" onClick={() => setSelected(c)}>
                  <td className="td font-mono text-xs"><button className="text-left hover:text-heat" onClick={() => setSelected(c)}>{c.id}</button></td>
                  <td className="td max-w-sm truncate">{preview(c.input)}</td>
                  <td className="td max-w-xs truncate text-muted">{preview(c.expected_output)}</td>
                  <td className="td"><div className="flex flex-wrap gap-1">{c.tags.map((t) => <Badge key={t} className="border-line text-muted">{t}</Badge>)}</div></td>
                </tr>
              ))}
              {!cases.data.items.length && <tr><td colSpan={4} className="td py-8 text-center text-muted">No cases match these filters.</td></tr>}
            </tbody>
          </table>
          <Pager offset={offset} limit={25} total={cases.data.total} onChange={setOffset} />
        </div>
      )}

      {versions.data && (
        <section><h3 className="mb-2 text-sm font-semibold">Version history</h3>
          <ol className="panel divide-y divide-line/60 text-sm">
            {[...versions.data].reverse().map((v) => (
              <li key={v.id} className="flex flex-wrap justify-between gap-2 px-3 py-2">
                <span><span className="font-medium">v{v.version}</span> <span className="text-muted">{v.note}</span></span>
                <span className="text-xs text-muted">{v.case_count} cases, <span className="font-mono">{shortId(v.content_hash)}</span>, {ago(v.created_at)}</span>
              </li>
            ))}
          </ol></section>
      )}

      <Dialog open={!!selected} onOpenChange={(o) => !o && setSelected(null)} title={selected?.id ?? ""} wide>
        {selected && <pre className="overflow-x-auto rounded bg-canvas p-3 font-mono text-xs">{JSON.stringify(selected, null, 2)}</pre>}
      </Dialog>
      <ImportDialog open={dialog === "import"} onOpenChange={(o) => setDialog(o ? "import" : null)} dataset={dataset} projectId={dataset.project_id} />
      <Dialog open={dialog === "add"} onOpenChange={(o) => setDialog(o ? "add" : null)} title="Add a test case" description="Adding a case creates a new dataset version; earlier versions stay unchanged.">
        <AddCase dataset={dataset} onDone={() => setDialog(null)} />
      </Dialog>
      <Dialog open={dialog === "dup"} onOpenChange={(o) => setDialog(o ? "dup" : null)} title="Duplicate dataset">
        <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); dup.mutate(undefined, { onSuccess: () => { toast.success(`Created ${dupName}`); setDialog(null); }, onError: toast.error }); }}>
          <Field label="New name" htmlFor="dup-name"><Input id="dup-name" value={dupName} onChange={(e) => setDupName(e.target.value)} /></Field>
          <div className="flex justify-end"><Button variant="primary">Duplicate</Button></div>
        </form>
      </Dialog>
    </div>
  );
}

export default function Datasets() {
  const projectId = useCurrentProjectId();
  const datasets = useDatasets(projectId);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const selected = datasets.data?.find((d) => d.id === selectedId) ?? datasets.data?.[0] ?? null;
  return (
    <>
      <PageHeader title="Datasets" description="Versioned test cases. Every edit creates a new version, so runs always point at exact inputs."
        actions={<Button variant="primary" disabled={!projectId} onClick={() => setCreating(true)}><Plus size={15} />Create dataset</Button>} />
      {!projectId ? <Empty title="Choose or create a project first" /> : datasets.isLoading ? <Loading /> : datasets.error ? <ErrorState error={datasets.error} /> : !datasets.data?.length ? (
        <Empty title="No datasets in this project" action={<Button variant="primary" onClick={() => setCreating(true)}>Create dataset</Button>}>
          Paste JSONL here, or run <Code>evalforge dataset import cases.jsonl</Code>.
        </Empty>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[15rem_minmax(0,1fr)]">
          <ul className="space-y-1" aria-label="Datasets">
            {datasets.data.map((d) => (
              <li key={d.id}><button onClick={() => setSelectedId(d.id)} aria-current={d.id === selected?.id}
                className={`w-full rounded px-3 py-2 text-left ${d.id === selected?.id ? "bg-raised" : "hover:bg-raised/60"}`}>
                <span className="block text-sm font-medium">{d.name}</span>
                <span className="text-xs text-muted">{d.kind}, v{d.latest_version}, {d.case_count} cases</span>
              </button></li>
            ))}
          </ul>
          {selected && <DatasetPanel key={selected.id} dataset={selected} />}
        </div>
      )}
      {projectId && <ImportDialog open={creating} onOpenChange={setCreating} dataset={null} projectId={projectId} />}
    </>
  );
}
