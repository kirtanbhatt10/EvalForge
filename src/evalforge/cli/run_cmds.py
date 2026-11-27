"""`evalforge run`, `evalforge runs ...` and `evalforge compare`."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import typer
from rich.progress import BarColumn, MofNCompleteColumn, Progress, TextColumn, TimeElapsedColumn
from rich.table import Table

from evalforge.cli import render
from evalforge.cli.context import Exit, State, get_state, handle_errors
from evalforge.core.models import RunSettings
from evalforge.errors import ConfigurationError
from evalforge.regression.compare import RegressionReport
from evalforge.regression.gates import GateResult, QualityGates, evaluate_gates

runs_app = typer.Typer(help="List and inspect experiment runs.", no_args_is_help=True)


def _resolve_dataset(state: State, forge: Any, dataset: str | None) -> str:
    cfg = state.config()
    if dataset is None:
        if cfg and cfg.datasets:
            return cfg.datasets[0].name
        raise ConfigurationError("no dataset given (use --dataset NAME or a .jsonl path)")
    path = Path(dataset)
    if path.suffix in {".json", ".jsonl"}:
        if not path.is_file():
            raise ConfigurationError(f"dataset file not found: {path}")
        return str(forge.create_dataset(path.stem, path=path)["name"])
    return dataset


def run_experiment(
    state: State,
    *,
    project: str | None,
    dataset: str | None,
    model: str | None,
    evaluators: list[str] | None,
    judge: str | None,
    concurrency: int | None,
    name: str | None,
    allow_custom: bool,
    kind: str = "evaluation",
) -> tuple[Any, dict[str, Any]]:
    cfg = state.config()
    forge = state.forge(project)
    ds_name = _resolve_dataset(state, forge, dataset)
    model_name = model or (cfg.default_model if cfg else None)
    if not model_name:
        models = forge.models()
        if len(models) != 1:
            raise ConfigurationError("specify --model (or default_model in evalforge.yaml)")
        model_name = models[0].name
    specs: list[Any] = (
        [{"type": e} for e in evaluators]
        if evaluators
        else (cfg.evaluators if cfg else [{"type": "not_empty"}])
    )
    settings = cfg.run if cfg else RunSettings()
    if concurrency:
        settings = settings.model_copy(update={"concurrency": concurrency})
    total = next((d["case_count"] for d in forge.datasets() if d["name"] == ds_name), 0)

    progress = Progress(
        TextColumn("[bold]evaluating[/]"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=state.err,
        transient=True,
        disable=state.json_mode,
    )
    with progress:
        task = progress.add_task("run", total=total or None)
        run = asyncio.run(
            forge.aevaluate(
                ds_name,
                model_name,
                specs,
                judge=judge or (cfg.judge_model if cfg else None),
                settings=settings,
                name=name,
                kind=kind,
                allow_custom_code=allow_custom,
                base_dir=cfg.base_dir if cfg else None,
                on_progress=lambda done, _t: progress.update(task, completed=done),
            )
        )
    return forge, run.refresh()


@runs_app.command("list")
def runs_list(
    ctx: typer.Context,
    project: str | None = typer.Option(None, "--project", "-p"),
    limit: int = typer.Option(20, min=1, max=500),
    status: str | None = typer.Option(None, help="queued|running|completed|failed|cancelled"),
) -> None:
    """List recent experiment runs."""
    state = get_state(ctx)
    with handle_errors(state):
        forge = state.forge(project, sync=False)
        rows, total = forge.experiments.list(forge.project_id, limit=limit, status=status)

        def human() -> None:
            t = Table(header_style="bold", show_edge=False)
            for col in ("id", "name", "model", "status", "pass rate", "gate", "created"):
                t.add_column(col)
            for r in rows:
                sm = r["summary"] or {}
                gate = {True: "[green]pass[/]", False: "[red]fail[/]", None: "—"}[r["gate_passed"]]
                pr = sm.get("pass_rate")
                t.add_row(
                    r["id"][:12],
                    r["name"][:40],
                    r["model_name"],
                    r["status"],
                    "—" if pr is None else f"{pr:.1%}",
                    gate,
                    str(r["created_at"])[:19],
                )
            state.out.print(t)
            state.out.print(f"[dim]{len(rows)} of {total}[/]")

        state.emit({"items": rows, "total": total}, human)


@runs_app.command("inspect")
def runs_inspect(
    ctx: typer.Context,
    ref: str = typer.Argument("latest", help="Experiment id, 'latest' or 'previous'"),
    project: str | None = typer.Option(None, "--project", "-p"),
    failures: bool = typer.Option(False, "--failures", help="Show failing cases"),
) -> None:
    """Show an experiment's configuration, summary and (optionally) failures."""
    state = get_state(ctx)
    with handle_errors(state):
        forge = state.forge(project, sync=False)
        run = forge.experiment(ref)
        exp = run.refresh()
        failed = [r.model_dump(mode="json") for r in run.failures()] if failures else []

        def human() -> None:
            from evalforge.core.models import ExperimentSummary

            if exp["summary"]:
                render.summary(state.out, exp, ExperimentSummary.model_validate(exp["summary"]))
            rec = exp["reproducibility"]
            state.out.print(
                f"\n  dataset {rec['dataset_name']} v{rec['dataset_version']} "
                f"({rec['dataset_hash'][:12]})  provider {rec['provider_type']}  "
                f"reproducibility [bold]{rec['reproducibility']}[/]"
            )
            for f in failed:
                bad = [m["name"] for m in f["metrics"] if m["status"] in {"fail", "error"}]
                state.out.print(f"  [red]✘[/] {f['case_id']}: {', '.join(bad) or f['error']}")
                state.out.print(f"      output: {(f['output'] or '')[:160]!r}")

        state.emit({**exp, "failures": failed}, human)


def compare_runs(
    state: State, project: str | None, baseline: str, candidate: str
) -> tuple[Any, RegressionReport]:
    cfg = state.config()
    forge = state.forge(project, sync=False)
    return forge, forge.compare(baseline, candidate, cfg.regression if cfg else None)


def register(app: typer.Typer) -> None:
    @app.command("run")
    def run(
        ctx: typer.Context,
        project: str | None = typer.Option(None, "--project", "-p"),
        dataset: str | None = typer.Option(
            None, "--dataset", "-d", help="Dataset name or path to .json/.jsonl"
        ),
        model: str | None = typer.Option(None, "--model", "-m", help="Model configuration name"),
        evaluator: list[str] | None = typer.Option(
            None, "--evaluator", "-e", help="Evaluator type (repeatable)"
        ),
        judge: str | None = typer.Option(None, help="Model configuration used as judge"),
        concurrency: int | None = typer.Option(None, min=1, max=64),
        name: str | None = typer.Option(None, help="Experiment name"),
        baseline: str | None = typer.Option(
            None, help="Compare against this run (id, latest, latest-success)"
        ),
        gate: bool = typer.Option(True, "--gate/--no-gate", help="Enforce quality_gates"),
        allow_custom_evaluators: bool = typer.Option(
            False, help="Allow sandboxed custom-code evaluators from evalforge.yaml"
        ),
        output: Path | None = typer.Option(None, "--output", "-o", help="Write JSON result"),
    ) -> None:
        """Run an evaluation. Exits 1 if configured quality gates fail."""
        state = get_state(ctx)
        with handle_errors(state):
            from evalforge.core.models import ExperimentSummary

            forge, exp = run_experiment(
                state,
                project=project,
                dataset=dataset,
                model=model,
                evaluators=evaluator,
                judge=judge,
                concurrency=concurrency,
                name=name,
                allow_custom=allow_custom_evaluators,
            )
            summary = ExperimentSummary.model_validate(exp["summary"])
            cfg = state.config()
            report = None
            if baseline:
                report = forge.compare(baseline, exp["id"], cfg.regression if cfg else None)
            gate_result: GateResult | None = None
            if gate and cfg and cfg.quality_gates:
                gate_result = evaluate_gates(cfg.quality_gates, summary, regression=report)
                forge.experiments.record_gate(exp["id"], gate_result)
            if exp["status"] != "completed":
                gate_result = gate_result or GateResult(passed=False, checks=[])
            payload = {
                "experiment": forge.experiments.get(exp["id"]),
                "summary": summary,
                "gates": gate_result,
                "regression": report,
            }
            if output:
                import json

                output.write_text(
                    json.dumps(
                        {
                            k: (v.model_dump(mode="json") if hasattr(v, "model_dump") else v)
                            for k, v in payload.items()
                        },
                        indent=2,
                        default=str,
                    )
                )

            def human() -> None:
                render.summary(state.out, exp, summary)
                if report:
                    render.comparison(state.out, report)
                if gate_result:
                    render.gates(state.out, gate_result)
                if exp["status"] != "completed":
                    state.out.print(f"[red]experiment {exp['status']}: {exp['error']}[/]")

            state.emit(payload, human)
            if gate_result is not None and not gate_result.passed:
                raise typer.Exit(Exit.CHECK_FAILED)

    @app.command("compare")
    def compare(
        ctx: typer.Context,
        baseline: str = typer.Option("previous", help="id | latest-success | previous"),
        candidate: str = typer.Option("latest", help="id | latest"),
        project: str | None = typer.Option(None, "--project", "-p"),
        fail_on_regression: bool = typer.Option(
            True,
            "--fail-on-regression/--no-fail",
            help="Exit 1 on a regression or failed gate; --no-fail only reports",
        ),
    ) -> None:
        """Compare two runs. Exits 1 when the candidate regressed or gates fail."""
        state = get_state(ctx)
        with handle_errors(state):
            _, report = compare_runs(state, project, baseline, candidate)
            cfg = state.config()
            gate_result = None
            if cfg and cfg.quality_gates:
                from evalforge.core.models import ExperimentSummary

                forge = state.forge(project, sync=False)
                cand = forge.experiments.get(report.candidate_id)
                gate_result = evaluate_gates(
                    QualityGates.model_validate(cfg.quality_gates.model_dump()),
                    ExperimentSummary.model_validate(cand["summary"]),
                    regression=report,
                )

            forge_ = state.forge(project, sync=False)
            datasets = {
                forge_.experiments.get(x)["reproducibility"].get("dataset_name")
                for x in (report.baseline_id, report.candidate_id)
            }
            warning = (
                f"runs used different datasets ({', '.join(sorted(map(str, datasets)))}); "
                "only cases with the same id are compared"
                if len(datasets) > 1
                else None
            )

            def human() -> None:
                if warning:
                    state.out.print(f"[yellow]warning:[/] {warning}")
                render.comparison(state.out, report)
                if gate_result:
                    render.gates(state.out, gate_result)

            state.emit({"regression": report, "gates": gate_result, "warning": warning}, human)
            failed = fail_on_regression and (
                report.regressed or (gate_result is not None and not gate_result.passed)
            )
            if failed:
                raise typer.Exit(Exit.CHECK_FAILED)
