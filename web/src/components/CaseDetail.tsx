import { KindBadge, StatusBadge } from "@/components/Badges";
import { Button } from "@/components/ui/button";
import type { CaseResult } from "@/lib/types";
import { ms, num, usd } from "@/lib/utils";

function Block({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="label">{label}</p>
      <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-words rounded bg-canvas p-3 font-mono text-xs">{children}</pre>
    </div>
  );
}

const show = (v: unknown) => (v === null || v === undefined ? "Not stored (privacy mode or none)" : typeof v === "string" ? v : JSON.stringify(v, null, 2));

export function CaseDetail({ result, onReview }: { result: CaseResult; onReview?: (status: "pass" | "fail") => void }) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3 text-xs text-muted">
        <StatusBadge status={result.status} />
        <span>latency {ms(result.latency_ms)}</span>
        <span>tokens {result.usage.input_tokens} in, {result.usage.output_tokens} out</span>
        <span>{usd(result.cost_usd)} est.</span>
        {result.retries > 0 && <span>{result.retries} retries</span>}
      </div>
      {result.error && <p role="alert" className="rounded border border-fail/40 p-3 text-sm text-fail">{result.error_type}: {result.error}</p>}
      <div className="grid gap-3 md:grid-cols-2">
        <Block label="Input">{show(result.input)}</Block>
        <Block label="Expected output">{show(result.expected_output)}</Block>
      </div>
      <Block label="Model output">{show(result.output)}</Block>
      <div className="panel overflow-x-auto">
        <table className="w-full">
          <thead className="border-b border-line"><tr><th className="th">Metric</th><th className="th">Kind</th><th className="th">Result</th><th className="th text-right">Score</th><th className="th">Why</th></tr></thead>
          <tbody>{result.metrics.map((m) => (
            <tr key={m.name} className="border-b border-line/60 last:border-0">
              <td className="td font-medium">{m.name}</td><td className="td"><KindBadge kind={m.kind} /></td>
              <td className="td"><StatusBadge status={m.status} /></td>
              <td className="td text-right tabular-nums">{num(m.score)}{m.threshold !== null && <span className="text-muted"> / {m.threshold}</span>}</td>
              <td className="td max-w-md text-xs text-muted">{m.reason ?? ""}{m.details?.judge_prompt ? ` (judge ${String(m.details.judge_model)}, prompt ${String(m.details.judge_prompt)})` : ""}</td>
            </tr>))}</tbody>
        </table>
      </div>
      {onReview && (
        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line pt-3">
          <span className="mr-auto text-xs text-muted">A human review overrides the automated verdict for this case and is recorded as kind “human”.</span>
          <Button size="sm" variant="danger" onClick={() => onReview("fail")}>Mark as failed</Button>
          <Button size="sm" onClick={() => onReview("pass")}>Mark as passed</Button>
        </div>
      )}
    </div>
  );
}
