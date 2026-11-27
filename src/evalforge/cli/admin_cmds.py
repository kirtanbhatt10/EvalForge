"""`evalforge serve`, `evalforge apikey ...`, `evalforge data ...`"""

from __future__ import annotations

import typer

from evalforge.cli.context import Exit, fail, get_state, handle_errors

apikey_app = typer.Typer(help="Manage API keys for the self-hosted server.", no_args_is_help=True)
data_app = typer.Typer(help="Retention and data deletion.", no_args_is_help=True)


def _db(state):  # type: ignore[no-untyped-def]
    from evalforge.config import get_settings
    from evalforge.storage.db import Database

    settings = get_settings()
    if state.home:
        settings = settings.model_copy(update={"home": state.home})
    db = Database(settings.resolved_database_url())
    db.create_all()
    return db


@apikey_app.command("create")
def apikey_create(
    ctx: typer.Context,
    name: str = typer.Argument(...),
    project: list[str] | None = typer.Option(
        None, "--project", "-p", help="Restrict to project slug/id (repeatable)"
    ),
    admin: bool = typer.Option(False, help="Full access to all projects"),
) -> None:
    """Create an API key. The key is shown once and only its hash is stored."""
    state = get_state(ctx)
    with handle_errors(state):
        from evalforge.services.access import AccessService
        from evalforge.services.projects import ProjectService

        db = _db(state)
        if not admin and not project:
            fail(state, "choose --admin or at least one --project", Exit.USAGE)
        scopes = ["admin"] if admin else []
        with db.session() as s:
            for ref in project or []:
                scopes.append(f"project:{ProjectService(s).get(ref).id}")
        token, meta = AccessService(db).create_key(name, scopes)
        state.emit(
            {**meta, "key": token},
            lambda: (
                state.out.print(f"[green]created[/] key [bold]{name}[/] scopes={scopes}"),
                state.out.print(f"\n  {token}\n"),
                state.out.print("[yellow]Store it now — it cannot be shown again.[/]"),
            ),
            redact=False,  # the whole point of this command is to reveal the new key once
        )


@apikey_app.command("list")
def apikey_list(ctx: typer.Context) -> None:
    state = get_state(ctx)
    with handle_errors(state):
        from evalforge.services.access import AccessService

        keys = AccessService(_db(state)).list_keys()
        state.emit(
            keys,
            lambda: [
                state.out.print(
                    f"  {k['prefix']}…  {k['name']:<16} {k['scopes']}  "
                    f"{'[red]revoked[/]' if k['revoked'] else ''}"
                )
                for k in keys
            ],
        )


@apikey_app.command("revoke")
def apikey_revoke(ctx: typer.Context, key_id: str) -> None:
    state = get_state(ctx)
    with handle_errors(state):
        from evalforge.services.access import AccessService

        AccessService(_db(state)).revoke(key_id)
        state.emit({"revoked": key_id}, lambda: state.out.print(f"revoked {key_id}"))


@data_app.command("purge")
def purge(
    ctx: typer.Context,
    older_than_days: int = typer.Option(
        ..., min=0, help="Clear raw inputs/outputs older than N days"
    ),
    project: str | None = typer.Option(None, "--project", "-p"),
) -> None:
    """Retention: delete stored prompts and outputs (scores and metrics are kept)."""
    state = get_state(ctx)
    with handle_errors(state):
        forge = state.forge(project, sync=False) if project else None
        from evalforge.services.experiments import ExperimentService

        svc = forge.experiments if forge else ExperimentService(_db(state))
        n = svc.purge_raw_io(
            older_than_days=older_than_days, project_id=forge.project_id if forge else None
        )
        state.emit(
            {"purged_results": n}, lambda: state.out.print(f"cleared raw I/O on {n} results")
        )


@data_app.command("delete-project")
def delete_project(
    ctx: typer.Context,
    project: str = typer.Argument(...),
    yes: bool = typer.Option(False, "--yes", help="Confirm permanent deletion"),
) -> None:
    """Permanently delete a project and all of its data."""
    state = get_state(ctx)
    with handle_errors(state):
        from evalforge.services.projects import ProjectService

        if not yes:
            fail(
                state,
                f"this permanently deletes '{project}' and all its data; pass --yes",
                Exit.USAGE,
            )
        db = _db(state)
        with db.session() as s:
            ProjectService(s).delete(project)
        state.emit({"deleted": project}, lambda: state.out.print(f"deleted project {project}"))


def register(app: typer.Typer) -> None:
    @app.command("serve")
    def serve(
        host: str = typer.Option("127.0.0.1", help="Bind address (use 0.0.0.0 only behind auth)"),
        port: int = typer.Option(8000),
        no_auth: bool = typer.Option(
            False, "--no-auth", help="Disable API authentication (only allowed on localhost)"
        ),
        reload: bool = typer.Option(False),
    ) -> None:
        """Start the REST API (and dashboard, if built)."""
        import os

        try:
            import uvicorn
        except ImportError:
            typer.echo("server extras missing: pip install 'evalforge[server]'", err=True)
            raise typer.Exit(Exit.USAGE) from None
        if no_auth:
            if host not in {"127.0.0.1", "localhost", "::1"}:
                typer.echo("--no-auth is only allowed when binding to localhost", err=True)
                raise typer.Exit(Exit.USAGE)
            os.environ["EVALFORGE_AUTH_MODE"] = "disabled"
        elif not os.environ.get("EVALFORGE_ADMIN_API_KEY"):
            typer.echo(
                "note: no EVALFORGE_ADMIN_API_KEY set; create keys with "
                "`evalforge apikey create` or use --no-auth on localhost",
                err=True,
            )
        from evalforge.config import reset_settings_cache

        reset_settings_cache()
        uvicorn.run(
            "evalforge.server.app:create_app", factory=True, host=host, port=port, reload=reload
        )
