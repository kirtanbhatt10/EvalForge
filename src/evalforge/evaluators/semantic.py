"""Semantic evaluators.

Each runs in one of two explicitly labelled modes:

* ``heuristic`` (default): deterministic lexical approximation, ``kind=heuristic``.
  Fast, free, reproducible, but only a proxy for meaning.
* ``judge``: delegates to :class:`JudgeEvaluator`, ``kind=model``.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from evalforge.core.models import MetricScore, ScoreKind
from evalforge.evaluators.base import EvalContext, Evaluator, expected_text
from evalforge.evaluators.judge import JudgeEvaluator
from evalforge.evaluators.text import cosine, coverage, factual_claims, token_f1

Mode = Literal["heuristic", "judge"]


class _Semantic(Evaluator):
    kind = ScoreKind.HEURISTIC
    judge_criterion: ClassVar[str] = ""

    def __init__(self, *, mode: Mode = "heuristic", **kw: Any) -> None:
        super().__init__(**kw)
        self.mode = mode
        if mode == "judge":
            self._judge = JudgeEvaluator(
                self.judge_criterion, name=self.name, threshold=kw.get("threshold")
            )
            self.kind = ScoreKind.MODEL  # type: ignore[misc]

    def params(self) -> dict[str, Any]:
        return {"mode": self.mode}

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        if self.mode == "judge":
            return await self._judge.evaluate(ctx)
        return await self.heuristic(ctx)

    async def heuristic(self, ctx: EvalContext) -> MetricScore:  # pragma: no cover
        raise NotImplementedError


def _question(ctx: EvalContext) -> str:
    return str(ctx.case.input.get("prompt") or ctx.case.input.get("question") or "")


class SemanticSimilarity(_Semantic):
    """Cosine similarity of content-word frequency vectors (heuristic mode)."""

    type_name = "semantic_similarity"
    default_threshold = 0.5
    judge_criterion = "correctness"

    async def heuristic(self, ctx: EvalContext) -> MetricScore:
        ref = expected_text(ctx.case)
        if not ref:
            return self.skipped("case has no expected_output")
        return self.result(cosine(ctx.output, ref), details={"method": "tf-cosine"})


class AnswerCorrectness(_Semantic):
    """Token-level F1 against the reference answer (SQuAD-style) in heuristic mode."""

    type_name = "answer_correctness"
    default_threshold = 0.5
    judge_criterion = "correctness"

    async def heuristic(self, ctx: EvalContext) -> MetricScore:
        ref = expected_text(ctx.case)
        if not ref:
            return self.skipped("case has no expected_output")
        return self.result(token_f1(ctx.output, ref), details={"method": "token-f1"})


class AnswerRelevance(_Semantic):
    """Share of the question's content words addressed by the answer (heuristic mode)."""

    type_name = "answer_relevance"
    default_threshold = 0.4
    judge_criterion = "answer_relevance"

    async def heuristic(self, ctx: EvalContext) -> MetricScore:
        question = _question(ctx)
        if not question:
            return self.skipped("input has no 'prompt' or 'question'")
        if not ctx.output.strip():
            return self.result(0.0, reason="empty response")
        return self.result(coverage(question, ctx.output), details={"method": "question-coverage"})


class HallucinationIndicator(_Semantic):
    """1.0 = no unsupported numbers/named entities relative to context + reference.

    Heuristic mode flags *indicators* only; it cannot prove the absence of hallucination.
    """

    type_name = "hallucination"
    default_threshold = 0.8
    judge_criterion = "hallucination"

    async def heuristic(self, ctx: EvalContext) -> MetricScore:
        grounding = " ".join([*ctx.case.context, expected_text(ctx.case) or "", _question(ctx)])
        if not grounding.strip():
            return self.skipped("no context or expected_output to ground against")
        claims = factual_claims(ctx.output)
        if not claims:
            return self.result(1.0, details={"claims": 0})
        ground = grounding.lower()
        unsupported = sorted(c for c in claims if c not in ground)
        score = 1 - len(unsupported) / len(claims)
        return self.result(
            score,
            reason=f"unsupported claims: {unsupported[:10]}" if unsupported else None,
            details={"claims": len(claims), "unsupported": unsupported[:25]},
        )


class InstructionFollowing(_Semantic):
    """Judge-only by nature; heuristic mode checks metadata constraints when present."""

    type_name = "instruction_following"
    default_threshold = 0.7
    judge_criterion = "instruction_following"

    async def heuristic(self, ctx: EvalContext) -> MetricScore:
        must = ctx.case.metadata.get("must_include") or []
        must_not = ctx.case.metadata.get("must_not_include") or []
        if not must and not must_not:
            return self.skipped("heuristic mode needs metadata.must_include/must_not_include")
        low = ctx.output.lower()
        hits = sum(1 for m in must if m.lower() in low) + sum(
            1 for m in must_not if m.lower() not in low
        )
        total = len(must) + len(must_not)
        return self.result(hits / total, details={"checks": total, "satisfied": hits})
