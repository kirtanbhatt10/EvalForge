import { useState } from "react";
import { KeyRound, Trash2 } from "lucide-react";
import { KindBadge } from "@/components/Badges";
import { PageHeader } from "@/components/PageHeader";
import { Code, ErrorState, Loading } from "@/components/States";
import { toast } from "@/components/Toaster";
import { Button } from "@/components/ui/button";
import { Field, Input } from "@/components/ui/input";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useApiKeys, useApiMutation, useCurrentProjectId, useHealth, useMeta, useProject, useSettings } from "@/hooks/queries";
import { api } from "@/lib/api";
import { useAppStore } from "@/stores/app";
import { ago } from "@/lib/utils";

function Access() {
  const { apiKey, setApiKey } = useAppStore();
  const [draft, setDraft] = useState("");
  const health = useHealth();
  const keys = useApiKeys(true);
  const [name, setName] = useState("");
  const [created, setCreated] = useState<string | null>(null);
  const create = useApiMutation(() => api<{ key: string }>("/api-keys", { method: "POST", json: { name, scopes: ["admin"] } }), ["api-keys"]);
  const revoke = useApiMutation((id: string) => api(`/api-keys/${id}`, { method: "DELETE" }), ["api-keys"]);
  return (
    <div className="space-y-6">
      <section className="panel space-y-3 p-4">
        <h2 className="text-sm font-semibold">This browser</h2>
        <p className="text-sm text-muted">Server authentication: <span className="text-ink">{health.data?.auth_mode ?? "unknown"}</span>. The key below is kept only in this browser and sent only to this EvalForge server.</p>
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); setApiKey(draft || null); setDraft(""); toast.success(draft ? "API key saved" : "API key removed"); }}>
          <div className="w-80"><Field label={apiKey ? "Replace API key" : "API key"} htmlFor="k-in"><Input id="k-in" type="password" autoComplete="off" value={draft} placeholder={apiKey ? "A key is saved (hidden)" : "efk_…"} onChange={(e) => setDraft(e.target.value)} /></Field></div>
          <Button variant="primary">Save key</Button>
          {apiKey && <Button type="button" variant="ghost" onClick={() => { setApiKey(null); toast.success("API key removed"); }}>Remove saved key</Button>}
        </form>
      </section>
      <section className="panel space-y-3 p-4">
        <h2 className="text-sm font-semibold">Server API keys</h2>
        {keys.error ? <p className="text-sm text-muted">Admin access is required to manage keys. You can also use <Code>evalforge apikey create</Code>.</p> : (
          <>
            <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); create.mutate(undefined, { onSuccess: (r) => { setCreated(r.key); setName(""); }, onError: toast.error }); }}>
              <div className="w-64"><Field label="New admin key name" htmlFor="k-name"><Input id="k-name" required value={name} onChange={(e) => setName(e.target.value)} /></Field></div>
              <Button><KeyRound size={14} />Create key</Button>
            </form>
            {created && <div role="status" className="rounded border border-heat/40 p-3 text-sm">Copy this key now. It won't be shown again.<pre className="mt-2 select-all break-all font-mono text-xs">{created}</pre></div>}
            <ul className="divide-y divide-line/60 text-sm">{keys.data?.map((k) => (
              <li key={k.id} className="flex flex-wrap items-center gap-3 py-2"><span className="font-mono text-xs">{k.prefix}…</span><span className="font-medium">{k.name}</span>
                <span className="text-xs text-muted">{k.scopes.join(", ")}, last used {ago(k.last_used_at)}</span>
                {k.revoked ? <span className="ml-auto text-xs text-muted">revoked</span> : <Button size="sm" variant="danger" className="ml-auto" onClick={() => revoke.mutate(k.id, { onSuccess: () => toast.success("Key revoked") })}><Trash2 size={13} />Revoke</Button>}
              </li>))}</ul>
          </>
        )}
      </section>
    </div>
  );
}

export default function Settings() {
  const projectId = useCurrentProjectId();
  const project = useProject(projectId);
  const meta = useMeta();
  const settings = useSettings();
  return (
    <>
      <PageHeader title="Settings" description="Providers, evaluation defaults, privacy and access. Secrets never leave the server: only environment variable names are stored." />
      <Tabs defaultValue="providers">
        <TabsList><TabsTrigger value="providers">Providers</TabsTrigger><TabsTrigger value="evaluation">Evaluation</TabsTrigger>
          <TabsTrigger value="privacy">Storage and privacy</TabsTrigger><TabsTrigger value="access">Access</TabsTrigger></TabsList>
        <TabsContent value="providers" className="space-y-4">
          <section className="panel p-4"><h2 className="mb-2 text-sm font-semibold">Credentials detected on the server</h2>
            <ul className="grid gap-1 text-sm sm:grid-cols-2">{Object.entries(meta.data?.env_credentials ?? {}).map(([k, v]) => (
              <li key={k}><Code>{k}</Code> <span className={v ? "text-pass" : "text-muted"}>{v ? "set" : "not set"}</span></li>))}</ul>
            <p className="mt-2 text-xs text-muted">Only presence is reported. Set keys as environment variables on the server, then reference the variable name in a provider.</p></section>
          {project.error ? <ErrorState error={project.error} /> : project.data && (
            <section className="panel p-4"><h2 className="mb-2 text-sm font-semibold">Providers in {project.data.name}</h2>
              <ul className="space-y-1 text-sm">{project.data.providers.map((p) => (
                <li key={p.id}>{p.name} <span className="text-muted">({p.type}{p.base_url ? `, ${p.base_url}` : ""})</span> {p.api_key_env && <><Code>{p.api_key_env}</Code> <span className={p.api_key_configured ? "text-pass" : "text-fail"}>{p.api_key_configured ? "set" : "not set"}</span></>}</li>))}</ul>
              <p className="mt-2 text-xs text-muted">Add or edit providers and model configurations on the Projects page.</p></section>
          )}
        </TabsContent>
        <TabsContent value="evaluation">
          {meta.isLoading ? <Loading /> : (
            <div className="panel overflow-x-auto"><table className="w-full text-sm">
              <thead className="border-b border-line"><tr><th className="th">Evaluator</th><th className="th">Kind</th><th className="th">Version</th><th className="th">What it checks</th></tr></thead>
              <tbody>{Object.entries(meta.data?.evaluators ?? {}).map(([n, e]) => (
                <tr key={n} className="border-b border-line/60 last:border-0"><td className="td font-medium">{n}</td><td className="td"><KindBadge kind={e.kind} /></td><td className="td">{e.version}</td><td className="td text-muted">{e.doc}</td></tr>))}</tbody></table>
              <p className="border-t border-line px-3 py-2 text-xs text-muted">Judge prompts: {Object.entries(meta.data?.judge_prompts ?? {}).map(([k, v]) => `${k}@${v.version}`).join(", ")}</p></div>
          )}
        </TabsContent>
        <TabsContent value="privacy">
          {settings.data && (
            <dl className="panel grid gap-x-6 gap-y-3 p-4 text-sm sm:grid-cols-2">{Object.entries(settings.data).map(([k, v]) => (
              <div key={k} className="flex justify-between gap-4 border-b border-line/50 pb-2"><dt className="text-muted">{k.replace(/_/g, " ")}</dt><dd className="font-medium">{String(v ?? "not set")}</dd></div>))}</dl>
          )}
          <p className="mt-3 text-xs text-muted">Clear stored prompts and outputs with <Code>evalforge data purge --older-than-days N</Code>; delete a project and all its data with <Code>evalforge data delete-project</Code>. EvalForge sends no telemetry.</p>
        </TabsContent>
        <TabsContent value="access"><Access /></TabsContent>
      </Tabs>
    </>
  );
}
