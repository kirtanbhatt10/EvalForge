"""RAG-specific evaluators, kept separate from generic LLM metrics.

Conventions on a :class:`TestCase`:

* ``context``: the chunks retrieved for this query (what the model saw).
* ``expected_output``: the reference answer.
* ``metadata.retrieved_ids`` / ``metadata.relevant_ids``: optional ids for
  rank-based retrieval metrics.

Definitions follow the commonly used RAG metrics (e.g. as popularised by Ragas) but are
computed with lexical heuristics unless ``mode='judge'`` is chosen.
"""

from __future__ import annotations

from typing import Any

from evalforge.core.models import MetricScore, ScoreKind
from evalforge.evaluators.base import EvalContext, Evaluator, expected_text
from evalforge.evaluators.semantic import _Semantic
from evalforge.evaluators.text import coverage, sentences


class Faithfulness(_Semantic):
    """Fraction of answer sentences whose content words are mostly found in the context."""

    type_name = "faithfulness"
    default_threshold = 0.7
    judge_criterion = "faithfulness"

    def __init__(self, *, support_threshold: float = 0.6, **kw: Any) -> None:
        super().__init__(**kw)
        self.support_threshold = support_threshold

    def params(self) -> dict[str, Any]:
        return {**super().params(), "support_threshold": self.support_threshold}

    async def heuristic(self, ctx: EvalContext) -> MetricScore:
        if not ctx.case.context:
            return self.skipped("case has no context")
        sents = sentences(ctx.output)
        if not sents:
            return self.result(0.0, reason="empty response")
        context = " ".join(ctx.case.context)
        unsupported = [s for s in sents if coverage(s, context) < self.support_threshold]
        score = 1 - len(unsupported) / len(sents)
        return self.result(
            score,
            reason=f"{len(unsupported)} unsupported sentence(s)" if unsupported else None,
            details={"sentences": len(sents), "unsupported": [s[:200] for s in unsupported[:10]]},
        )


class ContextRelevance(_Semantic):
    """Mean share of query terms present in each retrieved chunk."""

    type_name = "context_relevance"
    default_threshold = 0.3
    judge_criterion = "context_relevance"

    async def heuristic(self, ctx: EvalContext) -> MetricScore:
        question = str(ctx.case.input.get("prompt") or ctx.case.input.get("question") or "")
        if not ctx.case.context or not question:
            return self.skipped("needs context and a prompt/question")
        scores = [coverage(question, chunk) for chunk in ctx.case.context]
        return self.result(sum(scores) / len(scores), details={"per_chunk": scores})


class ContextPrecision(Evaluator):
    """Rank-weighted precision of retrieved chunks that are relevant to the reference."""

    type_name = "context_precision"
    kind = ScoreKind.HEURISTIC
    default_threshold = 0.5

    def __init__(self, *, relevance_threshold: float = 0.3, **kw: Any) -> None:
        super().__init__(**kw)
        self.relevance_threshold = relevance_threshold

    def params(self) -> dict[str, Any]:
        return {"relevance_threshold": self.relevance_threshold}

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        ref = expected_text(ctx.case)
        if not ctx.case.context or not ref:
            return self.skipped("needs context and expected_output")
        relevant = [coverage(chunk, ref) >= self.relevance_threshold for chunk in ctx.case.context]
        if not any(relevant):
            return self.result(0.0, details={"relevant": relevant})
        hits, total = 0, 0.0
        for k, rel in enumerate(relevant, start=1):
            if rel:
                hits += 1
                total += hits / k
        return self.result(total / hits, details={"relevant": relevant})


class ContextRecall(Evaluator):
    """Share of reference-answer sentences attributable to the retrieved context."""

    type_name = "context_recall"
    kind = ScoreKind.HEURISTIC
    default_threshold = 0.6

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        ref = expected_text(ctx.case)
        if not ctx.case.context or not ref:
            return self.skipped("needs context and expected_output")
        ref_sents = sentences(ref) or [ref]
        context = " ".join(ctx.case.context)
        covered = [s for s in ref_sents if coverage(s, context) >= 0.5]
        return self.result(
            len(covered) / len(ref_sents),
            details={"reference_sentences": len(ref_sents), "covered": len(covered)},
        )


class RetrievalQuality(Evaluator):
    """Hit rate, recall@k and MRR from ``metadata.retrieved_ids`` vs ``relevant_ids``.

    This one is deterministic: it compares ids, not text.
    """

    type_name = "retrieval_quality"
    kind = ScoreKind.DETERMINISTIC
    default_threshold = 0.5

    def __init__(self, *, k: int | None = None, **kw: Any) -> None:
        super().__init__(**kw)
        self.k = k

    def params(self) -> dict[str, Any]:
        return {"k": self.k}

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        retrieved = list(ctx.case.metadata.get("retrieved_ids") or [])
        relevant = set(ctx.case.metadata.get("relevant_ids") or [])
        if not retrieved or not relevant:
            return self.skipped("needs metadata.retrieved_ids and metadata.relevant_ids")
        top = retrieved[: self.k] if self.k else retrieved
        found = [r for r in top if r in relevant]
        mrr = next((1 / i for i, r in enumerate(top, start=1) if r in relevant), 0.0)
        recall = len(set(found)) / len(relevant)
        return self.result(
            recall,
            details={"hit": bool(found), "recall_at_k": recall, "mrr": mrr, "k": len(top)},
        )
