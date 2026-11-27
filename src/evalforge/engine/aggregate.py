"""Streaming aggregation so summaries never require holding every result in memory."""

from __future__ import annotations

from dataclasses import dataclass, field

from evalforge.core.models import (
    CaseResult,
    CaseStatus,
    ExperimentSummary,
    MetricAggregate,
    MetricStatus,
    ScoreKind,
)


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    k = (len(ordered) - 1) * pct
    lo, hi = int(k), min(int(k) + 1, len(ordered) - 1)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (k - lo)


@dataclass
class _MetricAcc:
    kind: ScoreKind
    total: float = 0.0
    scored: int = 0
    passed: int = 0
    counted: int = 0
    errors: int = 0


@dataclass
class SummaryBuilder:
    statuses: dict[CaseStatus, int] = field(default_factory=lambda: dict.fromkeys(CaseStatus, 0))
    metrics: dict[str, _MetricAcc] = field(default_factory=dict)
    latencies: list[float] = field(default_factory=list)  # floats only: ~8 bytes per case
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0
    judge_cost: float = 0.0
    retries: int = 0

    def add(self, result: CaseResult) -> None:
        self.statuses[result.status] += 1
        if result.latency_ms is not None:
            self.latencies.append(result.latency_ms)
        self.input_tokens += result.usage.input_tokens
        self.output_tokens += result.usage.output_tokens
        self.cost += result.cost_usd
        self.retries += result.retries
        for m in result.metrics:
            acc = self.metrics.setdefault(m.name, _MetricAcc(kind=m.kind))
            self.judge_cost += m.cost_usd
            if m.status == MetricStatus.SKIPPED:
                continue
            if m.status == MetricStatus.ERROR:
                acc.errors += 1
                continue
            acc.counted += 1
            if m.score is not None:
                acc.total += m.score
                acc.scored += 1
            if m.status == MetricStatus.PASS:
                acc.passed += 1

    def build(self) -> ExperimentSummary:
        total = sum(self.statuses.values())
        lat = self.latencies
        total_cost = self.cost + self.judge_cost
        return ExperimentSummary(
            total_cases=total,
            passed=self.statuses[CaseStatus.PASS],
            failed=self.statuses[CaseStatus.FAIL],
            errored=self.statuses[CaseStatus.ERROR],
            needs_review=self.statuses[CaseStatus.NEEDS_REVIEW],
            pass_rate=self.statuses[CaseStatus.PASS] / total if total else 0.0,
            metrics={
                name: MetricAggregate(
                    name=name,
                    kind=acc.kind,
                    mean=acc.total / acc.scored if acc.scored else None,
                    pass_rate=acc.passed / acc.counted if acc.counted else 0.0,
                    count=acc.counted,
                    errors=acc.errors,
                )
                for name, acc in self.metrics.items()
            },
            latency_p50_ms=percentile(lat, 0.5),
            latency_p95_ms=percentile(lat, 0.95),
            latency_mean_ms=sum(lat) / len(lat) if lat else None,
            input_tokens=self.input_tokens,
            output_tokens=self.output_tokens,
            total_cost_usd=round(total_cost, 6),
            judge_cost_usd=round(self.judge_cost, 6),
            cost_per_100_cases_usd=round(total_cost / total * 100, 6) if total else 0.0,
            retries=self.retries,
        )
