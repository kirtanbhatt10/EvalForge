"""`evalforge report ...`"""

from __future__ import annotations

from pathlib import Path

import typer

from evalforge.cli.context import get_state, handle_errors

app = typer.Typer(help="Export reports.", no_args_is_help=True)


@app.command("export")
def export(
    ctx: typer.Context,
    experiment: str = typer.Argument("latest", help="Experiment id or 'latest'"),
    fmt: str = typer.Option("markdown", "--format", "-f", help="markdown | json | html"),
    output: Path | None = typer.Option(None, "--output", "-o"),
    baseline: str | None = typer.Option(None, help="Export a comparison against this run"),
    project: str | None = typer.Option(None, "--project", "-p"),
) -> None:
    """Export an experiment (or a baseline comparison) report."""
    state = get_state(ctx)
    with handle_errors(state):
        if fmt not in {"markdown", "json", "html"}:
            raise typer.BadParameter("format must be markdown, json or html")
        forge = state.forge(project, sync=False)
        if baseline:
            text = forge.export_comparison(forge.compare(baseline, experiment), fmt)
        else:
            text = forge.export_report(experiment, fmt)
        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(text, encoding="utf-8")
            state.err.print(f"[green]wrote[/] {output}")
        else:
            typer.echo(text, nl=False)
