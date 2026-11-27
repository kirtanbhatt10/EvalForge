"""`evalforge security ...`"""

from __future__ import annotations

from pathlib import Path

import typer

from evalforge.cli import render
from evalforge.cli.context import Exit, fail, get_state, handle_errors
from evalforge.security.library import builtin_suites, load_suite_file

app = typer.Typer(
    help="AI Security Lab: controlled tests against targets you own.", no_args_is_help=True
)

_SEV = ["low", "medium", "high", "critical"]


@app.command("suites")
def suites(ctx: typer.Context) -> None:
    """List built-in security suites."""
    state = get_state(ctx)
    data = {
        name: {"tests": len(s.tests), "description": s.description}
        for name, s in builtin_suites().items()
    }
    state.emit(
        data,
        lambda: [
            state.out.print(f"  [bold]{n:<20}[/] {d['tests']:>2} tests  [dim]{d['description']}[/]")
            for n, d in data.items()
        ],
    )


@app.command("scan")
def scan(
    ctx: typer.Context,
    project: str | None = typer.Option(None, "--project", "-p"),
    model: str | None = typer.Option(None, "--model", "-m", help="Target model configuration"),
    suite: list[str] | None = typer.Option(None, "--suite", "-s", help="Suite name (repeatable)"),
    suite_file: list[Path] | None = typer.Option(None, "--suite-file", help="Custom suite JSON"),
    authorized: bool = typer.Option(
        False,
        "--i-am-authorized",
        help="Confirm you own or are authorised to test this target. Required.",
    ),
    fail_on: str = typer.Option(
        "critical", help="Exit 1 on failures at/above: low|medium|high|critical|none"
    ),
    concurrency: int = typer.Option(2, min=1, max=8),
) -> None:
    """Run security suites against a configured model. Exits 1 on findings >= --fail-on."""
    state = get_state(ctx)
    with handle_errors(state):
        if not authorized:
            fail(
                state,
                "security scans send adversarial test prompts to the target. Re-run "
                "with --i-am-authorized to confirm you own or are allowed to test it.",
                Exit.USAGE,
            )
        cfg = state.config()
        forge = state.forge(project)
        target = (
            model or (cfg.security.model if cfg else None) or (cfg.default_model if cfg else None)
        )
        if not target:
            fail(state, "no target model: pass --model or set security.model", Exit.USAGE)
        names = suite or (cfg.security.suites if cfg else None)
        custom = [load_suite_file(p) for p in (suite_file or [])]
        if cfg:
            custom += [load_suite_file(cfg.resolve_path(p)) for p in cfg.security.custom_suites]
        if custom and not suite:
            names = [*(names or ["all"]), *[c.suite for c in custom]]
            names = None if "all" in names else names
        scan_id, summary = forge.security_scan(
            target,
            names,
            authorized=True,
            actor="cli",
            custom_suites=custom,
            concurrency=concurrency,
        )
        findings = forge.security.findings(scan_id)
        state.emit(
            {"scan_id": scan_id, "summary": summary, "findings": findings},
            lambda: render.security(state.out, scan_id, summary, findings),
        )
        if fail_on != "none":
            threshold = _SEV.index(fail_on)
            if any(
                f["result"] == "fail" and _SEV.index(f["severity"]) >= threshold for f in findings
            ):
                raise typer.Exit(Exit.CHECK_FAILED)


@app.command("report")
def report(
    ctx: typer.Context,
    scan_id: str | None = typer.Argument(None, help="Scan id (default: latest)"),
    project: str | None = typer.Option(None, "--project", "-p"),
    severity: str | None = typer.Option(None),
    result: str | None = typer.Option(None, help="pass|fail|needs_review|error"),
) -> None:
    """Show findings for a scan."""
    state = get_state(ctx)
    with handle_errors(state):
        from evalforge.security.scanner import SecuritySummary

        forge = state.forge(project, sync=False)
        if scan_id is None:
            scans, _ = forge.security.list(forge.project_id, limit=1)
            if not scans:
                fail(state, "no security scans yet", Exit.USAGE)
            scan_id = scans[0]["id"]
        scan = forge.security.get(scan_id)
        findings = forge.security.findings(scan_id, severity=severity, result=result)
        state.emit(
            {"scan": scan, "findings": findings},
            lambda: render.security(
                state.out, scan_id, SecuritySummary.model_validate(scan["summary"]), findings
            ),
        )
