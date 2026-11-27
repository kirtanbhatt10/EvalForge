"""Report export (JSON / Markdown / self-contained HTML). All dynamic text is escaped."""

from __future__ import annotations

import html
import json
from typing import Any, Literal

from evalforge.regression.compare import RegressionReport

Format = Literal["json", "markdown", "html"]


def _fmt(v: Any, pct: bool = False) -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        return f"{v:.1%}" if pct else f"{v:.4g}"
    return str(v)


def experiment_markdown(exp: dict[str, Any], failures: list[dict[str, Any]]) -> str:
    sm = exp.get("summary") or {}
    rec = exp.get("reproducibility") or {}
    lines = [
        f"# EvalForge report — {exp['name']}",
        "",
        f"- Experiment: `{exp['id']}`  ",
        f"- Status: **{exp['status']}**  ",
        f"- Model config: `{exp['model_name']}` ({rec.get('provider_type')}: "
        f"`{(rec.get('model_config_snapshot') or {}).get('model')}`)  ",
        f"- Dataset: `{rec.get('dataset_name')}` v{rec.get('dataset_version')} "
        f"(`{str(rec.get('dataset_hash', ''))[:12]}`)  ",
        f"- Reproducibility: {rec.get('reproducibility')}  ",
        f"- EvalForge version: {rec.get('evalforge_version')}",
        "",
        "## Summary",
        "",
        "| Cases | Passed | Failed | Errors | Needs review | Pass rate | p95 latency | Est. cost |",
        "|---|---|---|---|---|---|---|---|",
        f"| {sm.get('total_cases')} | {sm.get('passed')} | {sm.get('failed')} | "
        f"{sm.get('errored')} | {sm.get('needs_review')} | {_fmt(sm.get('pass_rate'), True)} | "
        f"{_fmt(sm.get('latency_p95_ms'))} ms | ${_fmt(sm.get('total_cost_usd'))} |",
        "",
        "## Metrics",
        "",
        "| Metric | Kind | Mean | Pass rate | Count | Errors |",
        "|---|---|---|---|---|---|",
    ]
    for name, m in (sm.get("metrics") or {}).items():
        lines.append(
            f"| {name} | {m['kind']} | {_fmt(m['mean'])} | {_fmt(m['pass_rate'], True)} "
            f"| {m['count']} | {m['errors']} |"
        )
    lines += [
        "",
        "_Model-judged (`model`) and `heuristic` scores are estimates, not ground "
        "truth. Costs are estimates from configured pricing._",
        "",
    ]
    if failures:
        lines += ["## Failures", ""]
        for f in failures[:100]:
            failed = [m["name"] for m in f.get("metrics", []) if m["status"] in {"fail", "error"}]
            lines.append(
                f"- `{f['case_id']}` ({f['status']}): {', '.join(failed) or f.get('error')}"
            )
    return "\n".join(lines) + "\n"


def comparison_markdown(rep: RegressionReport) -> str:
    lines = [
        "# EvalForge regression report",
        "",
        f"- Baseline: `{rep.baseline_id}`  ",
        f"- Candidate: `{rep.candidate_id}`  ",
        f"- Regressed: **{'yes' if rep.regressed else 'no'}** (severity: {rep.severity.value})",
        "",
    ]
    if rep.reasons:
        lines += ["## Why", ""] + [f"- {r}" for r in rep.reasons] + [""]
    lines += [
        "## Metrics",
        "",
        "| Metric | Baseline | Candidate | Δ | Regressed |",
        "|---|---|---|---|---|",
    ]
    for d in rep.metrics:
        lines.append(
            f"| {d.name} | {_fmt(d.baseline)} | {_fmt(d.candidate)} | "
            f"{_fmt(d.delta)} | {'⚠️ ' + d.severity.value if d.regressed else ''} |"
        )
    lines += ["", f"## New failures ({len(rep.new_failures)})", ""]
    for c in rep.new_failures:
        lines.append(f"### `{c.case_id}` — {c.severity.value}")
        lines.append(f"Failed metrics: {', '.join(c.failed_metrics) or 'error'}")
        lines.append(f"\n**Baseline output**\n\n```\n{(c.baseline_output or '')[:800]}\n```")
        lines.append(f"\n**Candidate output**\n\n```\n{(c.candidate_output or '')[:800]}\n```\n")
    lines += [f"## Resolved failures ({len(rep.resolved_failures)})", ""]
    lines += [f"- `{c.case_id}`" for c in rep.resolved_failures]
    return "\n".join(lines) + "\n"


def markdown_to_html(title: str, md: str) -> str:
    """Minimal, safe rendering: content is escaped and shown preformatted."""
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{html.escape(title)}</title>"
        "<style>body{font:14px/1.5 ui-sans-serif,system-ui;max-width:960px;margin:2rem auto;"
        "padding:0 1rem;color:#111}pre{white-space:pre-wrap;background:#f6f6f7;padding:1rem;"
        "border-radius:8px}</style></head><body>"
        f"<pre>{html.escape(md)}</pre></body></html>"
    )


def render(data: dict[str, Any], md: str, fmt: Format, title: str) -> str:
    if fmt == "json":
        return json.dumps(data, indent=2, default=str)
    if fmt == "markdown":
        return md
    return markdown_to_html(title, md)
