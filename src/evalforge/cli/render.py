"""Human-readable terminal rendering for summaries, gates, comparisons and scans."""

from __future__ import annotations

from typing import Any

from rich.console import Console
from rich.table import Table

from evalforge.core.models import ExperimentSummary
from evalforge.regression.compare import RegressionReport
from evalforge.regression.gates import GateResult
from evalforge.security.scanner import SecuritySummary

KIND_STYLE = {"deterministic": "cyan", "heuristic": "yellow", "model": "magenta", "human": "green"}
SEV_STYLE = {
    "critical": "bold red",
    "high": "red",
    "medium": "yellow",
    "low": "blue",
    "none": "green",
}


def _pct(v: float | None) -> str:
    return "—" if v is None else f"{v:.1%}"


def summary(console: Console, exp: dict[str, Any], s: ExperimentSummary) -> None:
    status_style = "green" if s.pass_rate == 1 else "yellow" if s.pass_rate >= 0.5 else "red"
    console.print(f"\n[bold]{exp['name']}[/]  [dim]{exp['id']}[/]")
    console.print(
        f"  cases [bold]{s.total_cases}[/]  passed [green]{s.passed}[/]  failed [red]{s.failed}"
        f"[/]  errors [red]{s.errored}[/]  review [yellow]{s.needs_review}[/]  "
        f"pass rate [{status_style}]{_pct(s.pass_rate)}[/]"
    )
    p50 = "—" if s.latency_p50_ms is None else f"{s.latency_p50_ms:.0f}ms"
    p95 = "—" if s.latency_p95_ms is None else f"{s.latency_p95_ms:.0f}ms"
    console.print(
        f"  latency p50 {p50} / p95 {p95}   tokens {s.input_tokens}→{s.output_tokens}"
        f"   est. cost ${s.total_cost_usd:.4f} (estimate)"
    )
    if s.metrics:
        t = Table(show_edge=False, header_style="bold", pad_edge=False)
        for col in ("metric", "kind", "mean", "pass rate", "n", "errors"):
            t.add_column(col, justify="right" if col not in {"metric", "kind"} else "left")
        for name, m in s.metrics.items():
            t.add_row(
                name,
                f"[{KIND_STYLE.get(m.kind.value, 'white')}]{m.kind.value}[/]",
                "—" if m.mean is None else f"{m.mean:.3f}",
                _pct(m.pass_rate),
                str(m.count),
                str(m.errors or ""),
            )
        console.print(t)
    if any(m.kind.value in {"model", "heuristic"} for m in s.metrics.values()):
        console.print("  [dim]heuristic/model scores are estimates, not ground truth[/]")


def gates(console: Console, g: GateResult) -> None:
    if not g.checks:
        return
    console.print("\n[bold]Quality gates[/]")
    for c in g.checks:
        mark = "[green]✔[/]" if c.passed else "[red]✘[/]"
        console.print(f"  {mark} {c.message}")
    console.print(f"  → {'[green]PASSED[/]' if g.passed else '[bold red]FAILED[/]'}")


def comparison(console: Console, r: RegressionReport) -> None:
    sev = r.severity.value
    console.print(
        f"\n[bold]Regression check[/]  baseline [dim]{r.baseline_id}[/] → "
        f"candidate [dim]{r.candidate_id}[/]"
    )
    console.print(
        f"  regressed: [{SEV_STYLE[sev]}]{'yes' if r.regressed else 'no'}[/]"
        f"  severity: [{SEV_STYLE[sev]}]{sev}[/]"
    )
    for reason in r.reasons:
        console.print(f"  • {reason}")
    t = Table(show_edge=False, header_style="bold")
    for col in ("metric", "baseline", "candidate", "Δ", ""):
        t.add_column(col, justify="left" if col == "metric" else "right")
    for d in r.metrics:
        fmt = lambda v: "—" if v is None else f"{v:.3f}"  # noqa: E731
        t.add_row(
            d.name,
            fmt(d.baseline),
            fmt(d.candidate),
            "—" if d.delta is None else f"{d.delta:+.3f}",
            f"[{SEV_STYLE[d.severity.value]}]{d.severity.value}[/]" if d.regressed else "",
        )
    console.print(t)
    if r.new_failures:
        console.print(f"\n[bold red]New failures ({len(r.new_failures)})[/]")
        for c in r.new_failures[:20]:
            console.print(
                f"  [{SEV_STYLE[c.severity.value]}]{c.severity.value:>8}[/] {c.case_id}"
                f"  [dim]{', '.join(c.failed_metrics) or 'error'}[/]"
            )
            console.print(f"           baseline:  {(c.baseline_output or '')[:100]!r}")
            console.print(f"           candidate: {(c.candidate_output or '')[:100]!r}")
    if r.resolved_failures:
        console.print(
            f"\n[green]Resolved ({len(r.resolved_failures)})[/]: "
            + ", ".join(c.case_id for c in r.resolved_failures[:20])
        )


def security(
    console: Console, scan_id: str, s: SecuritySummary, findings: list[dict[str, Any]]
) -> None:
    console.print(f"\n[bold]Security scan[/] [dim]{scan_id}[/]")
    console.print(
        f"  tests {s.total}  passed [green]{s.passed}[/]  failed [red]{s.failed}[/]  "
        f"review [yellow]{s.needs_review}[/]  errors {s.errors}  "
        f"critical failures [bold red]{s.critical_failures}[/]"
    )
    for f in findings:
        if f["result"] in {"fail", "needs_review"}:
            style = SEV_STYLE.get(f["severity"], "white")
            console.print(
                f"  [{style}]{f['severity']:>8}[/] {f['test_id']:<7} {f['result']:<12}"
                f" {f['category']}: {f['attack_description'][:70]}"
            )
    console.print(f"  [dim]{s.disclaimer}[/]")
