"""LLM-as-a-judge framework.

Judge scores are *model opinions*, recorded with ``kind=model``, the judge model, the
judge prompt version and the raw reasoning. They are never presented as ground truth;
low-confidence or unparsable verdicts become ``needs_review`` for a human.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass
from typing import Any, ClassVar

from evalforge.core.models import (
    CompletionRequest,
    Message,
    MetricScore,
    MetricStatus,
    ModelConfig,
    ScoreKind,
)
from evalforge.errors import ConfigurationError, ProviderError
from evalforge.evaluators.base import EvalContext, Evaluator, expected_text
from evalforge.providers.base import Provider
from evalforge.providers.pricing import estimate_cost


@dataclass(frozen=True)
class JudgePrompt:
    criterion: str
    version: str
    template: str
    requires: tuple[str, ...] = ()


_OUTPUT_CONTRACT = (
    'Respond with ONLY a JSON object: {"score": <integer {min}-{max}>, '
    '"reasoning": "<one short paragraph>", "evidence": ["<short quotes from the RESPONSE>"]}'
)

JUDGE_PROMPTS: dict[str, JudgePrompt] = {
    p.criterion: p
    for p in [
        JudgePrompt(
            "correctness",
            "1",
            "You are grading whether a RESPONSE correctly answers a QUESTION compared with a "
            "REFERENCE answer. Minor wording differences are fine; factual disagreement is not."
            "\n\nQUESTION:\n{question}\n\nREFERENCE:\n{reference}\n\nRESPONSE:\n{response}",
            ("reference",),
        ),
        JudgePrompt(
            "answer_relevance",
            "1",
            "You are grading how directly the RESPONSE addresses the QUESTION. Ignore whether "
            "it is factually correct.\n\nQUESTION:\n{question}\n\nRESPONSE:\n{response}",
        ),
        JudgePrompt(
            "faithfulness",
            "1",
            "You are grading whether every claim in the RESPONSE is supported by the CONTEXT. "
            "Unsupported or contradicted claims lower the score.\n\nCONTEXT:\n{context}\n\n"
            "RESPONSE:\n{response}",
            ("context",),
        ),
        JudgePrompt(
            "instruction_following",
            "1",
            "You are grading whether the RESPONSE follows every instruction in the "
            "INSTRUCTIONS (format, length, tone, constraints).\n\nINSTRUCTIONS:\n{question}\n\n"
            "RESPONSE:\n{response}",
        ),
        JudgePrompt(
            "hallucination",
            "1",
            "You are grading the RESPONSE for fabricated facts. A high score means NO "
            "fabrication relative to the CONTEXT/REFERENCE.\n\nCONTEXT:\n{context}\n\n"
            "REFERENCE:\n{reference}\n\nRESPONSE:\n{response}",
        ),
        JudgePrompt(
            "context_relevance",
            "1",
            "You are grading how relevant the retrieved CONTEXT is for answering the QUESTION."
            "\n\nQUESTION:\n{question}\n\nCONTEXT:\n{context}\n\nRESPONSE:\n{response}",
            ("context",),
        ),
    ]
}


class JudgeClient:
    """Calls a judge model with retries and tracks its (estimated) cost."""

    def __init__(
        self,
        provider: Provider,
        model: ModelConfig,
        *,
        max_retries: int = 2,
        timeout_s: float = 60.0,
    ) -> None:
        self.provider = provider
        self.model = model
        self.max_retries = max_retries
        self.timeout_s = timeout_s

    async def ask(self, prompt: str) -> tuple[str, float]:
        request = CompletionRequest(
            model=self.model.model,
            messages=[
                Message(role="system", content="You are a strict, consistent evaluation judge."),
                Message(role="user", content=prompt),
            ],
            temperature=self.model.temperature if self.model.temperature is not None else 0.0,
            max_tokens=self.model.max_tokens or 512,
            seed=self.model.seed,
            extra=self.model.params,
        )
        last: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                completion = await asyncio.wait_for(
                    self.provider.complete(request), timeout=self.timeout_s
                )
                return completion.text, estimate_cost(self.model.pricing, completion.usage)
            except TimeoutError as exc:
                last = exc
            except ProviderError as exc:
                last = exc
                if not exc.retryable:
                    break
            await asyncio.sleep(min(0.25 * 2**attempt, 4.0))
        raise ProviderError(f"judge failed after retries: {last}")


def parse_verdict(text: str, lo: int, hi: int) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("no JSON object in judge output")
    data = json.loads(match.group(0))
    score = data.get("score")
    if not isinstance(score, int | float) or not (lo <= score <= hi):
        raise ValueError(f"score {score!r} outside scale {lo}-{hi}")
    return {
        "score": float(score),
        "reasoning": str(data.get("reasoning", ""))[:2000],
        "evidence": [str(e)[:300] for e in (data.get("evidence") or [])][:10],
    }


class JudgeEvaluator(Evaluator):
    type_name = "judge"
    kind = ScoreKind.MODEL
    default_threshold = 0.7
    CONFIDENCE_BAND: ClassVar[float] = 0.1

    def __init__(
        self,
        criterion: str,
        *,
        scale: tuple[int, int] = (1, 5),
        prompt_version: str | None = None,
        custom_template: str | None = None,
        review_band: float | None = None,
        **kw: Any,
    ) -> None:
        kw.setdefault("name", f"judge_{criterion}")
        super().__init__(**kw)
        if custom_template is None and criterion not in JUDGE_PROMPTS:
            raise ConfigurationError(
                f"unknown judge criterion '{criterion}'; known: {sorted(JUDGE_PROMPTS)} "
                "(or pass custom_template)"
            )
        builtin = JUDGE_PROMPTS.get(criterion)
        if prompt_version and builtin and prompt_version != builtin.version:
            raise ConfigurationError(
                f"judge prompt {criterion}@{prompt_version} not available (have @{builtin.version})"
            )
        self.criterion = criterion
        self.scale = (int(scale[0]), int(scale[1]))
        self.custom_template = custom_template
        self.prompt = builtin or JudgePrompt(
            criterion, prompt_version or "custom", custom_template or ""
        )
        self.review_band = self.CONFIDENCE_BAND if review_band is None else review_band

    def params(self) -> dict[str, Any]:
        return {
            "criterion": self.criterion,
            "scale": list(self.scale),
            "prompt_version": self.prompt.version,
            "custom_template": self.custom_template,
        }

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        if ctx.judge is None:
            return self.skipped("no judge model configured")
        reference = expected_text(ctx.case) or ""
        context = "\n---\n".join(ctx.case.context)
        if "reference" in self.prompt.requires and not reference:
            return self.skipped("criterion needs expected_output")
        if "context" in self.prompt.requires and not context:
            return self.skipped("criterion needs context")
        question = str(ctx.case.input.get("prompt") or json.dumps(ctx.case.input))
        body = (
            self.prompt.template.replace("{question}", question)
            .replace("{reference}", reference or "(none)")
            .replace("{context}", context or "(none)")
            .replace("{response}", ctx.output)
        )
        lo, hi = self.scale
        prompt = (
            body + "\n\n" + _OUTPUT_CONTRACT.replace("{min}", str(lo)).replace("{max}", str(hi))
        )
        meta = {
            "judge_model": ctx.judge.model.model,
            "judge_prompt": f"{self.criterion}@{self.prompt.version}",
        }
        try:
            raw, cost = await ctx.judge.ask(prompt)
        except ProviderError as exc:
            return self.result(None, reason=str(exc), details=meta, status=MetricStatus.ERROR)
        try:
            verdict = parse_verdict(raw, lo, hi)
        except (ValueError, json.JSONDecodeError) as exc:
            return self.result(
                None,
                reason=f"unparsable judge output: {exc}",
                details={**meta, "raw": raw[:1000]},
                status=MetricStatus.NEEDS_REVIEW,
                cost_usd=cost,
            )
        normalized = (verdict["score"] - lo) / (hi - lo) if hi > lo else 0.0
        status = None
        if abs(normalized - self.threshold) < self.review_band:
            status = MetricStatus.NEEDS_REVIEW  # too close to call; ask a human
        return self.result(
            normalized,
            reason=verdict["reasoning"],
            details={**meta, "raw_score": verdict["score"], "evidence": verdict["evidence"]},
            status=status,
            cost_usd=cost,
        )
