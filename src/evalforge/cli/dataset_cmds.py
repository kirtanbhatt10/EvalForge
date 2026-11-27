"""`evalforge dataset ...`"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.table import Table

from evalforge.cli.context import Exit, get_state, handle_errors
from evalforge.datasets.io import load_dataset_file
from evalforge.errors import DatasetValidationError

app = typer.Typer(help="Create, validate, import and export datasets.", no_args_is_help=True)


@app.command("validate")
def validate(ctx: typer.Context, path: Path = typer.Argument(..., help=".json or .jsonl")) -> None:
    """Validate a dataset file without importing it. Exit 2 if invalid."""
    state = get_state(ctx)
    try:
        cases = load_dataset_file(path)
    except DatasetValidationError as exc:
        errors, message = exc.errors or [str(exc)], str(exc)
        state.emit(
            {"valid": False, "errors": errors},
            lambda: state.err.print(f"[red]invalid[/] {path}\n{message}"),
        )
        raise typer.Exit(Exit.USAGE) from None
    tags = sorted({t for c in cases for t in c.tags})
    state.emit(
        {"valid": True, "cases": len(cases), "tags": tags},
        lambda: state.out.print(
            f"[green]valid[/] {path}: {len(cases)} cases"
            + (f", tags: {', '.join(tags)}" if tags else "")
        ),
    )


def _import(
    ctx: typer.Context,
    path: Path,
    name: str | None,
    project: str | None,
    description: str,
    kind: str,
) -> None:
    state = get_state(ctx)
    with handle_errors(state):
        forge = state.forge(project)
        ds = forge.create_dataset(name or path.stem, path=path, description=description, kind=kind)
        state.emit(
            ds,
            lambda: state.out.print(
                f"[green]imported[/] {ds['case_count']} cases into [bold]{ds['name']}[/] "
                f"v{ds['latest_version']} (project {forge.project})"
            ),
        )


@app.command("create")
def create(
    ctx: typer.Context,
    path: Path = typer.Argument(..., help="Dataset file (.json/.jsonl)"),
    name: str | None = typer.Option(None, "--name", "-n", help="Defaults to the file name"),
    project: str | None = typer.Option(None, "--project", "-p"),
    description: str = typer.Option(""),
    kind: str = typer.Option("general", help="general | rag | agent | regression"),
) -> None:
    """Create a dataset from a file (a new version is added if it exists)."""
    _import(ctx, path, name, project, description, kind)


@app.command("import")
def import_(
    ctx: typer.Context,
    path: Path = typer.Argument(...),
    name: str | None = typer.Option(None, "--name", "-n"),
    project: str | None = typer.Option(None, "--project", "-p"),
    description: str = typer.Option(""),
    kind: str = typer.Option("general"),
) -> None:
    """Import a file as a new dataset version."""
    _import(ctx, path, name, project, description, kind)


@app.command("export")
def export(
    ctx: typer.Context,
    name: str = typer.Argument(...),
    output: Path | None = typer.Option(None, "--output", "-o", help="Write to file"),
    fmt: str = typer.Option("jsonl", "--format", "-f", help="jsonl | json"),
    version: int | None = typer.Option(None, help="Version (default latest)"),
    project: str | None = typer.Option(None, "--project", "-p"),
) -> None:
    """Export a dataset version."""
    state = get_state(ctx)
    with handle_errors(state):
        text = state.forge(project).export_dataset(name, fmt, version)
        if output:
            output.write_text(text, encoding="utf-8")
            state.err.print(f"[green]wrote[/] {output}")
        else:
            typer.echo(text, nl=False)


@app.command("list")
def list_datasets(
    ctx: typer.Context, project: str | None = typer.Option(None, "--project", "-p")
) -> None:
    """List datasets and their latest versions."""
    state = get_state(ctx)
    with handle_errors(state):
        rows = state.forge(project).datasets()

        def human() -> None:
            t = Table(header_style="bold", show_edge=False)
            for col in ("name", "kind", "version", "cases", "hash"):
                t.add_column(col)
            for r in rows:
                t.add_row(
                    r["name"],
                    r["kind"],
                    str(r["latest_version"]),
                    str(r["case_count"]),
                    (r["content_hash"] or "")[:12],
                )
            state.out.print(t)

        state.emit(rows, human)
