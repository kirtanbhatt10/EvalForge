import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertTriangle, Download } from "lucide-react";
import { SeverityBadge, StatusBadge } from "@/components/Badges";
import { useSeriesColors } from "@/components/Charts";
import { PageHeader } from "@/components/PageHeader";
import { Pager } from "@/components/Pager";
import { Code, Empty, ErrorState, Loading } from "@/components/States";
import { Button } from "@/components/ui/button";
import { Field, Select } from "@/components/ui/input";
import { useCurrentProjectId, useTrace, useTraces } from "@/hooks/queries";
import type { Span } from "@/lib/types";
import { ago, cn, download, ms, usd } from "@/lib/utils";

const KINDS = ["agent", "llm", "tool", "retrieval", "custom"];

function Json({ label, value }: { label: string; value: unknown }) {
  if (value === null || value === undefined) return null;
  return (<div><p className="label">{label}</p><pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words rounded bg-canvas p-2.5 font-mono text-xs">{typeof value === "string" ? value : JSON.stringify(value, null, 2)}</pre></div>);
}

function TraceDetail({ id }: { id: string }) {
  const trace = useTrace(id);
  const colors = useSeriesColors();
  const [selected, setSelected] = useState<string | null>(null);
  if (trace.isLoading) return <Loading />;
  if (trace.error) return <ErrorState error={trace.error} />;
  const { trace: t, analysis: a } = trace.data!;
  const total = Math.max(a.duration_ms ?? 0, ...a.timeline.map((n) => n.start_offset_ms + (n.latency_ms ?? 0)), 1);
  const spans = new Map<string, Span>(t.spans.map((s) => [s.span_id, s]));
  const span = selected ? spans.get(selected) : null;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div><Link to="/agents" className="text-xs text-muted hover:text-ink">Agent Inspector</Link>
          <h1 className="mt-1 text-xl font-semibold">{t.name}</h1>
          <div className="mt-1 flex flex-wrap gap-3 text-xs text-muted"><StatusBadge status={t.status} /><span>{ms(a.duration_ms)}</span>
            <span>{a.span_count} spans</span><span>{a.tool_calls} tool calls</span><span>{a.total_tokens} tokens</span><span>{usd(a.total_cost_usd)} est.</span></div></div>
        <Button size="sm" onClick={() => download(`trace-${t.trace_id.slice(0, 8)}.json`, JSON.stringify(t, null, 2), "application/json")}><Download size={14} />Export trace</Button>
      </div>
      {a.issues.length > 0 && (
        <section className="panel border-heat/40 p-4"><h2 className="mb-2 flex items-center gap-2 text-sm font-semibold"><AlertTriangle size={15} className="text-heat" />Detected issues</h2>
          <ul className="space-y-1.5 text-sm">{a.issues.map((i, n) => (
            <li key={n} className="flex flex-wrap items-center gap-2"><SeverityBadge severity={i.severity} /><span className="text-muted">{i.type.replace(/_/g, " ")}</span><span>{i.message}</span>
              {i.span_id && <button className="text-xs text-heat hover:underline" onClick={() => setSelected(i.span_id)}>Show span</button>}</li>))}</ul></section>
      )}
      {a.tool_sequence.length > 0 && <p className="text-sm"><span className="text-muted">Tool sequence: </span>{a.tool_sequence.map((name, i) => (
        <span key={i}>{i > 0 && <span className="text-muted"> then </span>}<Code>{name}</Code></span>))}</p>}
      <section className="panel">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-2.5"><h2 className="text-sm font-semibold">Timeline</h2>
          <div className="flex flex-wrap gap-3 text-2xs text-muted">{KINDS.map((k, i) => <span key={k} className="inline-flex items-center gap-1"><span className="h-2 w-3 rounded-sm" style={{ background: colors[i] }} />{k}</span>)}</div></div>
        <ol>{a.timeline.map((n) => {
          const left = (n.start_offset_ms / total) * 100;
          const width = Math.max(((n.latency_ms ?? 0) / total) * 100, 0.8);
          return (
            <li key={n.span_id}><button onClick={() => setSelected(n.span_id)} aria-pressed={selected === n.span_id}
              className={cn("grid w-full grid-cols-[minmax(9rem,16rem)_1fr_4.5rem] items-center gap-3 px-4 py-1.5 text-left text-xs hover:bg-raised/50", selected === n.span_id && "bg-raised")}>
              <span className="truncate" style={{ paddingLeft: n.depth * 14 }}>{n.error && <AlertTriangle size={11} className="mr-1 inline text-fail" aria-label="error" />}{n.name}</span>
              <span className="relative h-3.5 rounded-sm bg-canvas">
                <span className={cn("absolute inset-y-0 rounded-sm", n.error && "ring-2 ring-fail")} style={{ left: `${left}%`, width: `${width}%`, background: colors[Math.max(0, KINDS.indexOf(n.kind))] }} />
              </span>
              <span className="text-right tabular-nums text-muted">{ms(n.latency_ms)}</span>
            </button></li>);
        })}</ol>
      </section>
      {span && (
        <section className="panel space-y-3 p-4" aria-label="Span details">
          <div className="flex flex-wrap items-center gap-3"><h2 className="text-sm font-semibold">{span.name}</h2><span className="text-xs text-muted">{span.kind}{span.model ? `, model ${span.model}` : ""}</span>
            <span className="text-xs text-muted">{span.input_tokens + span.output_tokens} tokens, {usd(span.cost_usd)} est.</span></div>
          {span.error && <p role="alert" className="rounded border border-fail/40 p-2.5 text-sm text-fail">{span.error}</p>}
          <div className="grid gap-3 md:grid-cols-2"><Json label="Input" value={span.input} /><Json label="Output" value={span.output} />
            <Json label="Tool arguments" value={span.tool_args} /><Json label="Tool result" value={span.tool_result} /></div>
          <Json label="Attributes" value={Object.keys(span.attributes).length ? span.attributes : null} />
        </section>
      )}
    </div>
  );
}

export default function Agents() {
  const { traceId } = useParams();
  const projectId = useCurrentProjectId();
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const traces = useTraces(projectId, { status: status || undefined, offset });
  if (traceId) return <TraceDetail id={traceId} />;
  return (
    <>
      <PageHeader title="Agent Inspector" description="Step through recorded agent runs: model calls, tool calls, failures, loops and cost per step." />
      {!projectId ? <Empty title="Choose or create a project first" /> : (
        <>
          <div className="mb-3 w-44"><Field label="Status" htmlFor="t-status"><Select id="t-status" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
            <option value="">All</option><option value="ok">ok</option><option value="error">error</option></Select></Field></div>
          {traces.error ? <ErrorState error={traces.error} /> : traces.isLoading ? <Loading /> : !traces.data?.items.length ? (
            <Empty title="No traces recorded yet"><p>Record spans from your agent with the SDK: <Code>{"with forge.tracer().trace(\"agent\") as t: ..."}</Code></p></Empty>
          ) : (
            <div className="panel overflow-x-auto"><table className="w-full">
              <thead className="border-b border-line"><tr>{["Trace", "Status", "Duration", "Spans", "Tool calls", "Errors", "Est. cost", "Started"].map((h) => <th key={h} className="th">{h}</th>)}</tr></thead>
              <tbody>{traces.data.items.map((t) => (
                <tr key={t.id} className="border-b border-line/60 last:border-0 hover:bg-raised/40">
                  <td className="td"><Link to={`/agents/${t.id}`} className="font-medium hover:text-heat">{t.name}</Link><span className="ml-2 font-mono text-2xs text-muted">{t.run_id ?? t.trace_id.slice(0, 8)}</span></td>
                  <td className="td"><StatusBadge status={t.status} /></td><td className="td tabular-nums">{ms(t.duration_ms)}</td>
                  <td className="td tabular-nums">{t.span_count}</td><td className="td tabular-nums">{t.tool_calls}</td>
                  <td className={cn("td tabular-nums", t.errors > 0 && "text-fail")}>{t.errors}</td><td className="td tabular-nums">{usd(t.cost_usd)}</td>
                  <td className="td text-xs text-muted">{ago(t.started_at)}</td>
                </tr>))}</tbody></table>
              <Pager offset={offset} limit={50} total={traces.data.total} onChange={setOffset} /></div>
          )}
        </>
      )}
    </>
  );
}
