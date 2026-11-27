import { useNavigate } from "react-router-dom";
import type { CaseResult, CaseStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const CELL: Record<CaseStatus, string> = {
  pass: "bg-pass",
  fail: "bg-fail",
  error: "bg-fail/40 ring-1 ring-inset ring-fail",
  needs_review: "bg-review",
};
const LABEL: Record<CaseStatus, string> = { pass: "passed", fail: "failed", error: "errored", needs_review: "needs review" };

/**
 * One cell per test case, coloured by outcome. Aggregate scores can hide a single bad case;
 * this view cannot. `highlight` outlines cells (e.g. new failures in a comparison).
 */
export function VerdictStrip({
  results, highlight, experimentId, size = "md", label,
}: {
  results: Pick<CaseResult, "case_id" | "status">[];
  highlight?: Set<string>;
  experimentId?: string;
  size?: "sm" | "md";
  label?: string;
}) {
  const navigate = useNavigate();
  const counts = results.reduce<Record<string, number>>((a, r) => ({ ...a, [r.status]: (a[r.status] ?? 0) + 1 }), {});
  const summary = Object.entries(counts).map(([k, v]) => `${v} ${LABEL[k as CaseStatus]}`).join(", ");
  return (
    <div role="img" aria-label={`${label ? `${label}: ` : ""}${results.length} cases, ${summary}`}>
      <div className={cn("flex flex-wrap", size === "sm" ? "gap-[2px]" : "gap-[3px]")}>
        {results.map((r, i) => (
          <button
            key={r.case_id}
            type="button"
            title={`${r.case_id}: ${LABEL[r.status]}`}
            aria-label={`${r.case_id} ${LABEL[r.status]}`}
            onClick={experimentId ? () => navigate(`/experiments/${experimentId}?case=${encodeURIComponent(r.case_id)}`) : undefined}
            tabIndex={experimentId ? 0 : -1}
            style={{ animationDelay: `${Math.min(i * 6, 600)}ms` }}
            className={cn(
              "cell-in rounded-[2px]",
              size === "sm" ? "h-3 w-2" : "h-5 w-3",
              CELL[r.status],
              highlight?.has(r.case_id) && "outline outline-2 outline-offset-1 outline-heat",
              !experimentId && "cursor-default",
            )}
          />
        ))}
      </div>
    </div>
  );
}

export function VerdictLegend() {
  return (
    <div className="flex flex-wrap items-center gap-3 text-2xs text-muted">
      {(Object.keys(CELL) as CaseStatus[]).map((s) => (
        <span key={s} className="inline-flex items-center gap-1.5">
          <span className={cn("inline-block h-2.5 w-2 rounded-[2px]", CELL[s])} />
          {LABEL[s]}
        </span>
      ))}
    </div>
  );
}
