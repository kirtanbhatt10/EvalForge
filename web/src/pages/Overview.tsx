import { Link } from "react-router-dom";
import { GateBadge, StatusBadge } from "@/components/Badges";
import { PageHeader } from "@/components/PageHeader";
import { Code, Empty, ErrorState, Loading } from "@/components/States";
import { VerdictLegend, VerdictStrip } from "@/components/VerdictStrip";
import { useCurrentProjectId, useExperiments, useOverview, useProjects, useVerdicts } from "@/hooks/queries";
import type { Experiment } from "@/lib/types";
import { ago, ms, pct, usd } from "@/lib/utils";

function RunRow({ exp }: { exp: Experiment }) {
  const verdicts = useVerdicts(exp.id, exp.status === "completed");
  const s = exp.summary;
  return (
    <li className="grid gap-3 border-b border-line/70 px-4 py-3.5 last:border-0 md:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
      <div className="min-w-0">
        <Link to={`/experiments/${exp.id}`} className="block truncate font-medium hover:text-heat">{exp.name}</Link>
        <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-muted">
          <StatusBadge status={exp.status} /><span>{exp.model_name}</span><span>{ago(exp.created_at)}</span>
          {exp.kind === "regression" && <span className="text-heat">regression suite</span>}
        </div>
      </div>
      <div className="min-w-0">
        {exp.status === "running" || exp.status === "queued" ? (
          <div className="text-xs text-muted">
            <div className="h-1.5 overflow-hidden rounded bg-raised"><div className="h-full bg-heat transition-all" style={{ width: `${exp.progress * 100}%` }} /></div>
            <p className="mt-1">{exp.completed_cases} of {exp.total_cases} cases</p>
          </div>
        ) : verdicts.data ? (
          <VerdictStrip results={verdicts.data} experimentId={exp.id} label={exp.name} />
        ) : null}
        {s && (
          <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
            <span><span className="text-ink">{pct(s.pass_rate)}</span> passed</span>
            <span>p95 {ms(s.latency_p95_ms)}</span>
            <span>{usd(s.total_cost_usd)} est.</span>
            <GateBadge passed={exp.gate_passed} />
          </p>
        )}
      </div>
    </li>
  );
}

export default function Overview() {
  const projectId = useCurrentProjectId();
  const projects = useProjects();
  const overview = useOverview(projectId);
  const exps = useExperiments(projectId, { limit: 8 });

  if (projects.isLoading) return <Loading />;
  if (projects.error) return <ErrorState error={projects.error} onRetry={() => projects.refetch()} />;
  if (!projects.data?.length)
    return (
      <>
        <PageHeader title="Overview" />
        <Empty title="No projects yet">
          <p>Run <Code>evalforge demo</Code> for a complete offline walkthrough, or create a project and import a dataset to start evaluating.</p>
        </Empty>
      </>
    );

  const o = overview.data;
  return (
    <>
      <PageHeader title="Overview" description="Every square below is one test case from a real run. Aggregates can hide a failure; this view can't." />
      {o && (
        <dl className="mb-8 grid grid-cols-2 gap-x-6 gap-y-4 border-y border-line py-4 sm:grid-cols-4 lg:grid-cols-7">
          {[
            ["Experiments", o.total_experiments],
            ["Average pass rate", pct(o.average_pass_rate)],
            ["Passing cases", o.passing_cases],
            ["Failed cases", o.failed_cases],
            ["Security findings", o.security_findings],
            ["Saved regressions", o.regression_cases],
            ["Estimated cost", usd(o.estimated_total_cost_usd)],
          ].map(([k, v]) => (
            <div key={k as string}>
              <dt className="text-xs text-muted">{k}</dt>
              <dd className="mt-0.5 text-lg font-semibold tabular-nums">{v}</dd>
            </div>
          ))}
        </dl>
      )}
      <section aria-labelledby="latest-runs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2 id="latest-runs" className="text-sm font-semibold">Latest runs</h2><VerdictLegend />
        </div>
        {exps.error ? <ErrorState error={exps.error} /> : exps.isLoading ? <Loading /> : exps.data?.items.length ? (
          <ul className="panel">{exps.data.items.map((e) => <RunRow key={e.id} exp={e} />)}</ul>
        ) : (
          <Empty title="No runs in this project yet" action={<Link className="text-sm text-heat hover:underline" to="/experiments">Start an evaluation</Link>}>
            Pick a dataset and a model configuration to run your first evaluation.
          </Empty>
        )}
      </section>
    </>
  );
}
