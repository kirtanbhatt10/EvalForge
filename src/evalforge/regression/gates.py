"""CI/CD quality gates.

Thresholds are always user-configured; none of the values in examples are defaults.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from evalforge.core.models import ExperimentSummary
from evalforge.regression.compare import RegressionReport, Severity, metric_category


class QualityGates(BaseModel):
    model_config = ConfigDict(extra="forbid")

    minimum_pass_rate: float | None = Field(None, ge=0, le=1)
    minimum_accuracy: float | None = Field(None, ge=0, le=1)
    minimum_faithfulness: float | None = Field(None, ge=0, le=1)
    minimum_relevance: float | None = Field(None, ge=0, le=1)
    minimum_metrics: dict[str, float] = Field(default_factory=dict)
    maximum_latency_ms: float | None = Field(None, gt=0, description="Applied to p95 latency")
    maximum_cost_per_100_cases: float | None = Field(None, ge=0)
    maximum_errors: int | None = Field(None, ge=0)
    block_on_critical_security_failure: bool = True
    block_on_regression_severity: Severity | None = None
    maximum_new_failures: int | None = Field(None, ge=0)


class GateCheck(BaseModel):
    gate: str
    passed: bool
    actual: float | str | None
    limit: float | str | None
    message: str


class GateResult(BaseModel):
    passed: bool
    checks: list[GateCheck]

    @property
    def failures(self) -> list[GateCheck]:
        return [c for c in self.checks if not c.passed]


def _category_mean(summary: ExperimentSummary, category: str) -> float | None:
    means = [
        m.mean
        for n, m in summary.metrics.items()
        if metric_category(n) == category and m.mean is not None
    ]
    return sum(means) / len(means) if means else None


_SEV_RANK = {
    Severity.NONE: 0,
    Severity.LOW: 1,
    Severity.MEDIUM: 2,
    Severity.HIGH: 3,
    Severity.CRITICAL: 4,
}


def evaluate_gates(
    gates: QualityGates,
    summary: ExperimentSummary,
    *,
    regression: RegressionReport | None = None,
    security_critical_failures: int | None = None,
) -> GateResult:
    checks: list[GateCheck] = []

    def minimum(gate: str, actual: float | None, limit: float | None) -> None:
        if limit is None:
            return
        if actual is None:
            checks.append(
                GateCheck(
                    gate=gate,
                    passed=False,
                    actual=None,
                    limit=limit,
                    message=f"{gate}: no matching metric was computed",
                )
            )
            return
        ok = actual >= limit
        checks.append(
            GateCheck(
                gate=gate,
                passed=ok,
                actual=round(actual, 4),
                limit=limit,
                message=f"{gate}: {actual:.3f} {'>=' if ok else '<'} {limit}",
            )
        )

    def maximum(gate: str, actual: float | None, limit: float | None, unit: str = "") -> None:
        if limit is None or actual is None:
            return
        ok = actual <= limit
        checks.append(
            GateCheck(
                gate=gate,
                passed=ok,
                actual=round(actual, 4),
                limit=limit,
                message=f"{gate}: {actual:.2f}{unit} {'<=' if ok else '>'} {limit}{unit}",
            )
        )

    minimum("minimum_pass_rate", summary.pass_rate, gates.minimum_pass_rate)
    minimum("minimum_accuracy", _category_mean(summary, "accuracy"), gates.minimum_accuracy)
    minimum(
        "minimum_faithfulness", _category_mean(summary, "faithfulness"), gates.minimum_faithfulness
    )
    minimum("minimum_relevance", _category_mean(summary, "relevance"), gates.minimum_relevance)
    for name, limit in gates.minimum_metrics.items():
        agg = summary.metrics.get(name)
        minimum(f"minimum_metrics.{name}", agg.mean if agg else None, limit)
    maximum("maximum_latency_ms", summary.latency_p95_ms, gates.maximum_latency_ms, "ms")
    maximum(
        "maximum_cost_per_100_cases",
        summary.cost_per_100_cases_usd,
        gates.maximum_cost_per_100_cases,
        " USD (est.)",
    )
    if gates.maximum_errors is not None:
        maximum("maximum_errors", float(summary.errored), float(gates.maximum_errors))

    if gates.block_on_critical_security_failure:
        critical = security_critical_failures or 0
        if regression is not None:
            critical += len(regression.security_regressions)
        if security_critical_failures is not None or regression is not None:
            checks.append(
                GateCheck(
                    gate="block_on_critical_security_failure",
                    passed=critical == 0,
                    actual=critical,
                    limit=0,
                    message=f"critical security failures: {critical}",
                )
            )
    if regression is not None:
        if gates.maximum_new_failures is not None:
            n = len(regression.new_failures)
            checks.append(
                GateCheck(
                    gate="maximum_new_failures",
                    passed=n <= gates.maximum_new_failures,
                    actual=n,
                    limit=gates.maximum_new_failures,
                    message=f"new failures vs baseline: {n}",
                )
            )
        if gates.block_on_regression_severity is not None:
            ok = _SEV_RANK[regression.severity] < _SEV_RANK[gates.block_on_regression_severity]
            checks.append(
                GateCheck(
                    gate="block_on_regression_severity",
                    passed=ok,
                    actual=regression.severity.value,
                    limit=gates.block_on_regression_severity.value,
                    message=f"regression severity: {regression.severity.value}",
                )
            )
    return GateResult(passed=all(c.passed for c in checks), checks=checks)
