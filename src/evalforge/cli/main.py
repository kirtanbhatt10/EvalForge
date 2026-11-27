"""EvalForge command-line interface."""

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

import typer

from evalforge.cli import (
    admin_cmds,
    dataset_cmds,
    demo_cmds,
    project_cmds,
    regression_cmds,
    report_cmds,
    run_cmds,
    security_cmds,
)
from evalforge.cli.context import Exit, State, fail, get_state
from evalforge.sdk.config import DEFAULT_CONFIG_NAME, EXAMPLE_DATASET, TEMPLATE
from evalforge.version import __version__

app = typer.Typer(
    name="evalforge",
    help="EvalForge — test your AI. Trust your results.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    add_completion=False,
)


@app.callback()
def main(
    ctx: typer.Context,
    config: Path | None = typer.Option(
        None, "--config", "-c", envvar="EVALFORGE_CONFIG", help=f"Path to {DEFAULT_CONFIG_NAME}"
    ),
    home: Path | None = typer.Option(
        None, envvar="EVALFORGE_HOME", help="Local state directory (default .evalforge)"
    ),
    json_output: bool = typer.Option(False, "--json", help="Machine-readable JSON on stdout"),
    verbose: bool = typer.Option(False, "--verbose", "-v"),
) -> None:
    ctx.obj = State(config_path=config, home=home, json_mode=json_output, verbose=verbose)


@app.command()
def version(ctx: typer.Context) -> None:
    """Print the EvalForge version."""
    state = get_state(ctx)
    state.emit(
        {"version": __version__, "python": platform.python_version()},
        lambda: state.out.print(f"evalforge {__version__}"),
    )


@app.command()
def init(
    ctx: typer.Context,
    project: str = typer.Option(None, "--project", "-p", help="Project slug (default: folder)"),
    force: bool = typer.Option(False, help="Overwrite an existing evalforge.yaml"),
) -> None:
    """Create evalforge.yaml and an example dataset in the current directory."""
    state = get_state(ctx)
    target = state.config_path or Path(DEFAULT_CONFIG_NAME)
    if target.exists() and not force:
        fail(state, f"{target} already exists (use --force to overwrite)", Exit.USAGE)
    from evalforge.services.projects import slugify

    slug = slugify(project or Path.cwd().name)
    target.write_text(TEMPLATE.format(slug=slug, name=project or Path.cwd().name), "utf-8")
    ds = target.parent / "datasets" / "example.jsonl"
    created = [str(target)]
    if not ds.exists():
        ds.parent.mkdir(parents=True, exist_ok=True)
        ds.write_text(EXAMPLE_DATASET, "utf-8")
        created.append(str(ds))
    state.emit(
        {"created": created, "project": slug},
        lambda: (
            [state.out.print(f"[green]created[/] {c}") for c in created],
            state.out.print("\nnext: [bold]evalforge run[/]  (uses the offline mock provider)"),
        ),
    )


@app.command()
def doctor(ctx: typer.Context) -> None:
    """Check the environment, configuration and provider credentials."""
    state = get_state(ctx)
    checks: list[dict[str, object]] = []

    def check(name: str, ok: bool, detail: str, warn: bool = False) -> None:
        checks.append({"check": name, "ok": ok, "warning": warn and not ok, "detail": detail})

    check("python", sys.version_info >= (3, 12), platform.python_version())
    try:
        from evalforge.config import get_settings

        settings = get_settings()
        if state.home:
            settings = settings.model_copy(update={"home": state.home})
        url = settings.resolved_database_url()
        from evalforge.storage.db import Database

        Database(url).create_all()
        check("database", True, url.split("@")[-1])
    except Exception as exc:
        check("database", False, str(exc))
    try:
        cfg = state.config()
        check(
            "config",
            cfg is not None,
            str(state.config_path or "evalforge.yaml")
            if cfg
            else "no evalforge.yaml (run `evalforge init`)",
            warn=True,
        )
        for p in cfg.providers if cfg else []:
            if p.api_key_env:
                present = bool(os.environ.get(p.api_key_env))
                check(
                    f"provider:{p.name}",
                    present,
                    f"${p.api_key_env} {'is set' if present else 'is NOT set'}",
                    warn=True,
                )
            else:
                check(f"provider:{p.name}", True, f"{p.type} (no key needed)")
    except Exception as exc:
        check("config", False, str(exc))
    try:
        import fastapi  # noqa: F401

        check("server extras", True, "fastapi installed")
    except ImportError:
        check("server extras", False, "pip install 'evalforge[server]'", warn=True)

    hard_fail = any(not c["ok"] and not c["warning"] for c in checks)

    def human() -> None:
        for c in checks:
            mark = "[green]✔[/]" if c["ok"] else ("[yellow]![/]" if c["warning"] else "[red]✘[/]")
            state.out.print(f"  {mark} {c['check']:<20} {c['detail']}")

    state.emit({"ok": not hard_fail, "checks": checks}, human)
    if hard_fail:
        raise typer.Exit(Exit.USAGE)


app.add_typer(project_cmds.app, name="project")
app.add_typer(dataset_cmds.app, name="dataset")
app.add_typer(run_cmds.runs_app, name="runs")
app.add_typer(security_cmds.app, name="security")
app.add_typer(regression_cmds.app, name="regression")
app.add_typer(report_cmds.app, name="report")
app.add_typer(admin_cmds.apikey_app, name="apikey")
app.add_typer(admin_cmds.data_app, name="data")
run_cmds.register(app)
admin_cmds.register(app)
demo_cmds.register(app)


if __name__ == "__main__":  # pragma: no cover
    app()
