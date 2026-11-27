"""`evalforge regression ...`"""

from __future__ import annotations

import typer

from evalforge.cli import render
from evalforge.cli.context import Exit, get_state, handle_errors
from evalforge.core.models import ExperimentSummary

app = typer.Typer(help="Turn failures into permanent regression tests.", no_args_is_help=True)


@app.command("save")
def save(
    ctx: typer.Context,
    experiment: str = typer.Option(
        "latest", "--experiment", "-x", help="Run whose failures to save"
    ),
    case: list[str] | None = typer.Option(
        None, "--case", "-c", help="Specific case id (repeatable)"
    ),
    suite: str = typer.Option("default", "--suite", "-s"),
    baseline: str | None = typer.Option(None, help="Run to record as the known-good output"),
    reason: str = typer.Option(""),
    project: str | None = typer.Option(None, "--project", "-p"),
) -> None:
    """Save failing cases from a run into a regression suite."""
    state = get_state(ctx)
    with handle_errors(state):
        forge = state.forge(project, sync=False)
        saved = forge.save_regressions(
            experiment, case_ids=case, suite=suite, baseline=baseline, reason=reason
        )

        def human() -> None:
            if not saved:
                state.out.print("nothing to save: no failing cases in that run")
                return
            state.out.print(f"[green]saved[/] {len(saved)} case(s) to suite [bold]{suite}[/]")
            for c in saved:
                state.out.print(f"  • {c['case_id']}  [dim]{c['reason']}[/]")

        state.emit(saved, human)


@app.command("run")
def run(
    ctx: typer.Context,
    suite: str = typer.Option("default", "--suite", "-s"),
    model: str | None = typer.Option(None, "--model", "-m"),
    evaluator: list[str] | None = typer.Option(None, "--evaluator", "-e"),
    project: str | None = typer.Option(None, "--project", "-p"),
) -> None:
    """Run a regression suite. Exits 1 if any saved case still fails."""
    state = get_state(ctx)
    with handle_errors(state):
        import asyncio

        cfg = state.config()
        forge = state.forge(project)
        model_name = model or (cfg.default_model if cfg else None)
        if not model_name:
            raise typer.BadParameter("pass --model")
        evs = (
            [{"type": e} for e in evaluator]
            if evaluator
            else (cfg.evaluators if cfg else ["not_empty"])
        )
        run_ = asyncio.run(
            forge.arun_regression_suite(model_name, suite, evs, settings=cfg.run if cfg else None)
        )
        exp = run_.refresh()
        summary = ExperimentSummary.model_validate(exp["summary"])
        state.emit(
            {"experiment": exp, "summary": summary}, lambda: render.summary(state.out, exp, summary)
        )
        if summary.failed or summary.errored:
            raise typer.Exit(Exit.CHECK_FAILED)


@app.command("list")
def list_cases(
    ctx: typer.Context,
    suite: str | None = typer.Option(None, "--suite", "-s"),
    project: str | None = typer.Option(None, "--project", "-p"),
) -> None:
    """List saved regression cases."""
    state = get_state(ctx)
    with handle_errors(state):
        forge = state.forge(project, sync=False)
        rows = forge.regressions.list(forge.project_id, suite)
        state.emit(
            rows,
            lambda: (
                [
                    state.out.print(f"  {r['suite']:<12} {r['case_id']:<24} [dim]{r['reason']}[/]")
                    for r in rows
                ]
                or state.out.print("no regression cases saved")
            ),
        )
