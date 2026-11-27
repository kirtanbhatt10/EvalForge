"""Evaluator interface.

Every evaluator declares a :class:`ScoreKind` so results always say whether a score is
deterministic, a lexical heuristic, model-judged, or human-reviewed.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, ClassVar

from evalforge.core.models import Completion, MetricScore, MetricStatus, ScoreKind, TestCase

if TYPE_CHECKING:
    from evalforge.evaluators.judge import JudgeClient


@dataclass
class EvalContext:
    case: TestCase
    output: str
    completion: Completion | None = None
    judge: JudgeClient | None = None
    extra: dict[str, Any] = field(default_factory=dict)


class Evaluator(abc.ABC):
    type_name: ClassVar[str] = "base"
    kind: ClassVar[ScoreKind] = ScoreKind.DETERMINISTIC
    version: ClassVar[str] = "1"
    default_threshold: ClassVar[float] = 1.0

    def __init__(self, *, name: str | None = None, threshold: float | None = None) -> None:
        self.name = name or self.type_name
        self.threshold = self.default_threshold if threshold is None else float(threshold)

    @abc.abstractmethod
    async def evaluate(self, ctx: EvalContext) -> MetricScore: ...

    def params(self) -> dict[str, Any]:
        """Constructor parameters, recorded for reproducibility."""
        return {}

    def spec(self) -> dict[str, Any]:
        return {
            "type": self.type_name,
            "name": self.name,
            "version": self.version,
            "kind": self.kind.value,
            "threshold": self.threshold,
            **self.params(),
        }

    # ------------------------------------------------------------------ helpers

    def result(
        self,
        score: float | None,
        *,
        reason: str | None = None,
        details: dict[str, Any] | None = None,
        status: MetricStatus | None = None,
        cost_usd: float = 0.0,
    ) -> MetricScore:
        if status is None:
            if score is None:
                status = MetricStatus.ERROR
            else:
                status = MetricStatus.PASS if score >= self.threshold else MetricStatus.FAIL
        return MetricScore(
            name=self.name,
            score=None if score is None else round(float(score), 6),
            status=status,
            kind=self.kind,
            evaluator_version=self.version,
            threshold=self.threshold,
            reason=reason,
            details=details or {},
            cost_usd=cost_usd,
        )

    def skipped(self, reason: str) -> MetricScore:
        return self.result(None, reason=reason, status=MetricStatus.SKIPPED)


def expected_text(case: TestCase) -> str | None:
    exp = case.expected_output
    if exp is None:
        return None
    if isinstance(exp, str):
        return exp
    if isinstance(exp, dict) and isinstance(exp.get("text"), str):
        return exp["text"]
    return None
