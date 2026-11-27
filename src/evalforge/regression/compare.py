"""Baseline vs candidate comparison.

Aggregate scores are never the only signal: every case is compared individually and
new failures in critical categories (security, tool use, schema) are classified
independently, so a small overall improvement cannot hide a critical regression.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from evalforge.core.models import CaseResult, CaseStatus, ExperimentSummary


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    NONE = "none"


_RANK = {
    Severity.NONE: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}

CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "security": ("security", "injection", "jailbreak", "leak", "pii", "secret"),
    "tool": ("tool",),
    "schema": ("json_schema", "output_format", "schema"),
    "faithfulness": ("faithfulness",),
    "hallucination": ("hallucination",),
    "relevance": ("relevance",),
    "accuracy": ("exact_match", "contains", "correctness", "similarity", "regex", "keywords"),
}
CRITICAL_CATEGORIES = {"security", "tool"}
CRITICAL_TAGS = {"security", "critical", "safety"}


def metric_category(name: str) -> str:
    low = name.lower()
    for category, keys in CATEGORY_KEYWORDS.items():
        if any(k in low for k in keys):
            return category
    return "other"


class RegressionThresholds(BaseModel):
    max_metric_drop: float = Field(0.02, ge=0, description="Absolute drop in a metric mean")
    max_pass_rate_drop: float = Field(0.0, ge=0)
    max_latency_increase_pct: float = Field(25.0, ge=0)
    max_cost_increase_pct: float = Field(25.0, ge=0)
    max_new_failures: int = Field(0, ge=0)


class MetricDelta(BaseModel):
    name: str
    category: str
    baseline: float | None
    candidate: float | None
    delta: float | None
    pct_change: float | None
    regressed: bool
    severity: Severity


class CaseChange(BaseModel):
    case_id: str
    change: str  # new_failure | resolved | still_failing | new_case | removed_case
    baseline_status: str | None
    candidate_status: str | None
    baseline_output: str | None = None
    candidate_output: str | None = None
    failed_metrics: list[str] = Field(default_factory=list)
    metric_diffs: dict[str, dict[str, float | None]] = Field(default_factory=dict)
    categories: list[str] = Field(default_factory=list)
    severity: Severity = Severity.NONE
    tags: list[str] = Field(default_factory=list)


class RegressionReport(BaseModel):
    baseline_id: str | None = None
    candidate_id: str | None = None
    regressed: bool
    severity: Severity
    reasons: list[str]
    metrics: list[MetricDelta]
    pass_rate: dict[str, float]
    latency: dict[str, float | None]
    cost: dict[str, float]
    new_failures: list[CaseChange]
    resolved_failures: list[CaseChange]
    still_failing: int
    unmatched_cases: dict[str, int]
    security_regressions: list[CaseChange]
    thresholds: RegressionThresholds


def _pct(old: float | None, new: float | None) -> float | None:
    if old is None or new is None or old == 0:
        return None
    return (new - old) / abs(old) * 100


def _failing(status: CaseStatus | str) -> bool:
    return str(status) in {CaseStatus.FAIL.value, CaseStatus.ERROR.value}


def _case_severity(categories: set[str], tags: set[str]) -> Severity:
    if categories & CRITICAL_CATEGORIES or tags & CRITICAL_TAGS:
        return Severity.CRITICAL
    if "schema" in categories:
        return Severity.HIGH
    if categories & {"faithfulness", "hallucination", "accuracy"}:
        return Severity.MEDIUM
    return Severity.LOW


def compare(
    baseline_summary: ExperimentSummary,
    candidate_summary: ExperimentSummary,
    baseline_cases: dict[str, CaseResult],
    candidate_cases: dict[str, CaseResult],
    thresholds: RegressionThresholds | None = None,
    *,
    baseline_id: str | None = None,
    candidate_id: str | None = None,
) -> RegressionReport:
    th = thresholds or RegressionThresholds()
    reasons: list[str] = []
    worst = Severity.NONE

    def bump(sev: Severity) -> None:
        nonlocal worst
        if _RANK[sev] > _RANK[worst]:
            worst = sev

    # ---- metric aggregates
    deltas: list[MetricDelta] = []
    for name in sorted(set(baseline_summary.metrics) | set(candidate_summary.metrics)):
        b_agg = baseline_summary.metrics.get(name)
        c_agg = candidate_summary.metrics.get(name)
        bm, cm = (b_agg.mean if b_agg else None), (c_agg.mean if c_agg else None)
        delta = None if bm is None or cm is None else cm - bm
        category = metric_category(name)
        regressed = delta is not None and -delta > th.max_metric_drop
        sev = Severity.NONE
        if regressed:
            assert delta is not None
            sev = (
                Severity.CRITICAL
                if category in CRITICAL_CATEGORIES
                else Severity.HIGH
                if -delta > 4 * max(th.max_metric_drop, 0.01) or category == "schema"
                else Severity.MEDIUM
            )
            reasons.append(f"{name} dropped {bm:.3f} -> {cm:.3f} ({delta:+.3f})")
            bump(sev)
        deltas.append(
            MetricDelta(
                name=name,
                category=category,
                baseline=bm,
                candidate=cm,
                delta=delta,
                pct_change=_pct(bm, cm),
                regressed=regressed,
                severity=sev,
            )
        )

    # ---- per-case comparison
    new_failures: list[CaseChange] = []
    resolved: list[CaseChange] = []
    still = 0
    for case_id in sorted(set(baseline_cases) & set(candidate_cases)):
        b, c = baseline_cases[case_id], candidate_cases[case_id]
        b_fail, c_fail = _failing(b.status), _failing(c.status)
        if not b_fail and not c_fail:
            continue
        if b_fail and c_fail:
            still += 1
            continue
        failed = [
            m.name for m in (c if c_fail else b).metrics if m.status.value in {"fail", "error"}
        ]
        categories = {metric_category(n) for n in failed}
        if (c if c_fail else b).error_type:
            categories.add("error")
        diffs = {}
        for m in c.metrics:
            bm_ = b.metric(m.name)
            diffs[m.name] = {"baseline": bm_.score if bm_ else None, "candidate": m.score}
        change = CaseChange(
            case_id=case_id,
            change="new_failure" if c_fail else "resolved",
            baseline_status=str(b.status),
            candidate_status=str(c.status),
            baseline_output=b.output,
            candidate_output=c.output,
            failed_metrics=failed,
            metric_diffs=diffs,
            categories=sorted(categories),
            tags=c.tags,
        )
        if c_fail:
            change.severity = _case_severity(categories, set(c.tags))
            new_failures.append(change)
        else:
            resolved.append(change)

    security = [c for c in new_failures if c.severity == Severity.CRITICAL]
    if security:
        bump(Severity.CRITICAL)
        reasons.append(f"{len(security)} new critical (security/tool) failure(s)")
    if len(new_failures) > th.max_new_failures:
        bump(max((c.severity for c in new_failures), key=lambda s: _RANK[s]))
        reasons.append(f"{len(new_failures)} previously passing case(s) now fail")

    # ---- pass rate, latency, cost
    pr_drop = baseline_summary.pass_rate - candidate_summary.pass_rate
    if pr_drop > th.max_pass_rate_drop + 1e-9:
        bump(Severity.MEDIUM)
        reasons.append(
            f"pass rate {baseline_summary.pass_rate:.1%} -> {candidate_summary.pass_rate:.1%}"
        )
    lat_pct = _pct(baseline_summary.latency_p95_ms, candidate_summary.latency_p95_ms)
    if lat_pct is not None and lat_pct > th.max_latency_increase_pct:
        bump(Severity.LOW)
        reasons.append(f"p95 latency +{lat_pct:.1f}%")
    cost_pct = _pct(
        baseline_summary.cost_per_100_cases_usd, candidate_summary.cost_per_100_cases_usd
    )
    if cost_pct is not None and cost_pct > th.max_cost_increase_pct:
        bump(Severity.LOW)
        reasons.append(f"estimated cost per 100 cases +{cost_pct:.1f}%")

    return RegressionReport(
        baseline_id=baseline_id,
        candidate_id=candidate_id,
        regressed=worst != Severity.NONE,
        severity=worst,
        reasons=reasons,
        metrics=deltas,
        pass_rate={
            "baseline": baseline_summary.pass_rate,
            "candidate": candidate_summary.pass_rate,
        },
        latency={
            "baseline_p95_ms": baseline_summary.latency_p95_ms,
            "candidate_p95_ms": candidate_summary.latency_p95_ms,
            "pct_change": lat_pct,
        },
        cost={
            "baseline_per_100": baseline_summary.cost_per_100_cases_usd,
            "candidate_per_100": candidate_summary.cost_per_100_cases_usd,
        },
        new_failures=new_failures,
        resolved_failures=resolved,
        still_failing=still,
        unmatched_cases={
            "only_in_baseline": len(set(baseline_cases) - set(candidate_cases)),
            "only_in_candidate": len(set(candidate_cases) - set(baseline_cases)),
        },
        security_regressions=security,
        thresholds=th,
    )


def report_to_dict(report: RegressionReport) -> dict[str, Any]:
    return report.model_dump(mode="json")
