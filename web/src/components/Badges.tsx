import { Badge } from "@/components/ui/badge";
import type { Kind, Severity } from "@/lib/types";
import { cn } from "@/lib/utils";

const STATUS: Record<string, string> = {
  pass: "border-pass/40 text-pass", completed: "border-pass/40 text-pass",
  fail: "border-fail/40 text-fail", failed: "border-fail/40 text-fail", error: "border-fail/40 text-fail",
  needs_review: "border-review/40 text-review", running: "border-heat/40 text-heat",
  queued: "border-line text-muted", cancelled: "border-line text-muted", skipped: "border-line text-muted",
  ok: "border-pass/40 text-pass",
};

export function StatusBadge({ status }: { status: string }) {
  return <Badge className={STATUS[status] ?? "border-line text-muted"}>{status.replace("_", " ")}</Badge>;
}

const KIND_HELP: Record<Kind, string> = {
  deterministic: "Deterministic: the same output always gets the same score.",
  heuristic: "Heuristic: a lexical approximation. Useful signal, not ground truth.",
  model: "Model-judged: an LLM's opinion. Not ground truth; review borderline cases.",
  human: "Human-reviewed.",
};

export function KindBadge({ kind }: { kind: Kind }) {
  return (
    <Badge title={KIND_HELP[kind]} className={cn("border-current/30", {
      "text-kind-deterministic": kind === "deterministic",
      "text-kind-heuristic": kind === "heuristic",
      "text-kind-model": kind === "model",
      "text-kind-human": kind === "human",
    })}>
      {kind}
    </Badge>
  );
}

const SEV: Record<string, string> = {
  critical: "bg-fail text-white border-fail", high: "border-fail/50 text-fail",
  medium: "border-heat/50 text-heat", low: "border-line text-muted", none: "border-pass/40 text-pass",
};

export function SeverityBadge({ severity }: { severity: Severity | string }) {
  return <Badge className={SEV[severity] ?? "border-line text-muted"}>{severity}</Badge>;
}

export function GateBadge({ passed }: { passed: boolean | null }) {
  if (passed === null) return <span className="text-2xs text-muted">not gated</span>;
  return <Badge className={passed ? "border-pass/40 text-pass" : "bg-fail text-white border-fail"}>{passed ? "gate passed" : "gate failed"}</Badge>;
}
