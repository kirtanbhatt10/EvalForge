"""`evalforge project ...`"""

from __future__ import annotations

import typer
from rich.table import Table

from evalforge.cli.context import get_state, handle_errors
from evalforge.services.projects import ProjectService, project_dict

app = typer.Typer(help="Manage evaluation projects.", no_args_is_help=True)


@app.command("create")
def create(
    ctx: typer.Context,
    name: str = typer.Argument(..., help="Project name"),
    slug: str | None = typer.Option(None, help="URL-safe id (derived from name if omitted)"),
    description: str = typer.Option("", help="Description"),
    environment: str = typer.Option("development", help="Environment label"),
) -> None:
    """Create a project."""
    state = get_state(ctx)
    with handle_errors(state):
        from evalforge.config import get_settings
        from evalforge.storage.db import Database

        settings = get_settings()
        if state.home:
            settings = settings.model_copy(update={"home": state.home})
        db = Database(settings.resolved_database_url())
        db.create_all()
        with db.session() as s:
            p = ProjectService(s).create(
                name, slug=slug, description=description, environment=environment
            )
            data = project_dict(p)
        state.emit(
            data,
            lambda: state.out.print(
                f"[green]created[/] project [bold]{data['slug']}[/] ({data['id']})"
            ),
        )


@app.command("list")
def list_projects(ctx: typer.Context) -> None:
    """List projects in the local store."""
    state = get_state(ctx)
    with handle_errors(state):
        from evalforge.config import get_settings
        from evalforge.storage.db import Database

        settings = get_settings()
        if state.home:
            settings = settings.model_copy(update={"home": state.home})
        db = Database(settings.resolved_database_url())
        db.create_all()
        with db.session() as s:
            rows = [project_dict(p) for p in ProjectService(s).list()]

        def human() -> None:
            if not rows:
                state.out.print("no projects yet — run `evalforge project create <name>`")
                return
            t = Table(header_style="bold", show_edge=False)
            for col in ("slug", "name", "environment", "created"):
                t.add_column(col)
            for r in rows:
                t.add_row(r["slug"], r["name"], r["environment"], str(r["created_at"])[:19])
            state.out.print(t)

        state.emit(rows, human)
