"""`evalforge demo` — run the reproducible demo scenarios with the mock provider."""

from __future__ import annotations

from pathlib import Path

import typer

from evalforge.cli.context import Exit, get_state, handle_errors


def register(app: typer.Typer) -> None:
    @app.command("demo")
    def demo(
        ctx: typer.Context,
        directory: Path = typer.Option(
            Path("evalforge-demo"), "--dir", help="Where to write the demo project"
        ),
        scenario: list[str] | None = typer.Option(
            None, "--scenario", "-s", help="A, B, C, D or E (repeatable; default all)"
        ),
    ) -> None:
        """Run demo scenarios A-E offline. Results come from real (mock) executions."""
        state = get_state(ctx)
        with handle_errors(state):
            from evalforge.demo.scenarios import run_all_sync

            only = {s.upper() for s in scenario} if scenario else None
            if only and not only <= {"A", "B", "C", "D", "E"}:
                raise typer.BadParameter("scenarios are A, B, C, D, E")
            results = run_all_sync(directory, home=state.home, only=only)

            def human() -> None:
                state.out.print(f"[bold]EvalForge demo[/] (mock models, project in {directory})\n")
                for r in results:
                    mark = "[green]✔[/]" if r.passed_expectation else "[red]✘[/]"
                    state.out.print(f" {mark} [bold]{r.key}[/] {r.title}")
                    for k, v in r.details.items():
                        state.out.print(f"     [dim]{k}:[/] {v}")
                state.out.print(f"\nexplore: cd {directory} && evalforge runs list")

            state.emit([r.__dict__ for r in results], human)
            if not all(r.passed_expectation for r in results):
                raise typer.Exit(Exit.RUNTIME)
