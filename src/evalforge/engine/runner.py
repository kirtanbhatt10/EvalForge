"""Experiment runner: bounded concurrency, timeouts, retries and cancellation.

Results are streamed to ``on_result`` as each case finishes, so callers can persist
incrementally and report *real* progress.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Any

from evalforge.core.models import (
    CaseResult,
    CaseStatus,
    CompletionRequest,
    MetricScore,
    MetricStatus,
    ModelConfig,
    ModelPricing,
    RunSettings,
    TestCase,
)
from evalforge.engine.aggregate import SummaryBuilder
from evalforge.engine.prompt import build_messages
from evalforge.errors import ConfigurationError, EvalForgeError, ProviderError, ProviderTimeoutError
from evalforge.evaluators.base import EvalContext, Evaluator
from evalforge.evaluators.judge import JudgeClient
from evalforge.providers.base import Provider
from evalforge.providers.pricing import estimate_cost
from evalforge.utils.redact import redact_text

ResultCallback = Callable[[CaseResult], Awaitable[None] | None]


@dataclass
class RetryPolicy:
    max_retries: int = 2
    base_s: float = 0.5
    max_s: float = 20.0
    seed: int | None = None

    def delay(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(retry_after, self.max_s)
        jitter = random.Random(self.seed).random() if self.seed is not None else random.random()  # noqa: S311
        return min(self.base_s * (2**attempt) * (0.5 + jitter), self.max_s)


def case_status(metrics: list[MetricScore]) -> CaseStatus:
    statuses = {m.status for m in metrics}
    if MetricStatus.FAIL in statuses:
        return CaseStatus.FAIL
    if MetricStatus.NEEDS_REVIEW in statuses or MetricStatus.ERROR in statuses:
        return CaseStatus.NEEDS_REVIEW
    return CaseStatus.PASS


class ExperimentRunner:
    def __init__(
        self,
        *,
        provider: Provider,
        model: ModelConfig,
        evaluators: list[Evaluator],
        settings: RunSettings | None = None,
        judge: JudgeClient | None = None,
        pricing: ModelPricing | None = None,
    ) -> None:
        self.provider = provider
        self.model = model
        self.evaluators = evaluators
        self.settings = settings or RunSettings()
        self.judge = judge
        self.pricing = pricing if pricing is not None else model.pricing
        self.retry = RetryPolicy(
            max_retries=self.settings.max_retries,
            base_s=self.settings.backoff_base_s,
            max_s=self.settings.backoff_max_s,
        )
        self.cancel_event = asyncio.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    async def _call(self, request: CompletionRequest) -> tuple[object, int]:
        attempt = 0
        while True:
            try:
                completion = await asyncio.wait_for(
                    self.provider.complete(request), timeout=self.settings.timeout_s
                )
                return completion, attempt
            except TimeoutError:
                err: ProviderError = ProviderTimeoutError(
                    f"no response within {self.settings.timeout_s}s"
                )
            except ProviderError as exc:
                err = exc
            if not err.retryable or attempt >= self.retry.max_retries or self.cancel_event.is_set():
                err.attempts = attempt  # type: ignore[attr-defined]
                raise err
            await asyncio.sleep(self.retry.delay(attempt, err.retry_after))
            attempt += 1

    async def run_case(self, case: TestCase) -> CaseResult:
        store = self.settings.store_raw_io
        base: dict[str, Any] = {
            "case_id": case.id,
            "tags": case.tags,
            "input": case.input if store else None,
            "expected_output": case.expected_output if store else None,
        }
        try:
            messages = build_messages(case, self.model)
        except ConfigurationError as exc:
            return CaseResult(
                status=CaseStatus.ERROR, error=str(exc), error_type="ConfigurationError", **base
            )
        request = CompletionRequest(
            model=self.model.model,
            messages=messages,
            temperature=self.model.temperature,
            max_tokens=self.model.max_tokens,
            top_p=self.model.top_p,
            seed=self.model.seed,
            extra=self.model.params,
        )
        try:
            completion, retries = await self._call(request)
        except ProviderError as exc:
            return CaseResult(
                status=CaseStatus.ERROR,
                error=redact_text(str(exc)),
                error_type=type(exc).__name__,
                retries=getattr(exc, "attempts", 0),
                **base,
            )
        from evalforge.core.models import Completion

        assert isinstance(completion, Completion)
        ctx = EvalContext(
            case=case, output=completion.text, completion=completion, judge=self.judge
        )
        metrics: list[MetricScore] = []
        for ev in self.evaluators:
            try:
                metrics.append(await ev.evaluate(ctx))
            except EvalForgeError as exc:
                metrics.append(ev.result(None, reason=str(exc), status=MetricStatus.ERROR))
        return CaseResult(
            status=case_status(metrics),
            output=completion.text if store else None,
            metrics=metrics,
            latency_ms=round(completion.latency_ms, 3),
            usage=completion.usage,
            cost_usd=round(estimate_cost(self.pricing, completion.usage), 8),
            retries=retries,
            **base,
        )

    async def stream(self, cases: Iterable[TestCase]) -> AsyncIterator[CaseResult]:
        """Yield results as they complete; at most ``concurrency`` cases are in flight."""
        queue: asyncio.Queue[CaseResult | None] = asyncio.Queue(
            maxsize=self.settings.concurrency * 2
        )
        sem = asyncio.Semaphore(self.settings.concurrency)

        async def worker(case: TestCase) -> None:
            async with sem:
                if self.cancel_event.is_set():
                    return
                await queue.put(await self.run_case(case))

        async def producer() -> None:
            tasks: set[asyncio.Task[None]] = set()
            try:
                for case in cases:
                    if self.cancel_event.is_set():
                        break
                    await sem.acquire()  # backpressure: don't create unbounded tasks
                    sem.release()
                    task = asyncio.create_task(worker(case))
                    tasks.add(task)
                    task.add_done_callback(tasks.discard)
                if tasks:
                    await asyncio.gather(*tasks)
            finally:
                await queue.put(None)

        prod = asyncio.create_task(producer())
        try:
            while (item := await queue.get()) is not None:
                yield item
        finally:
            if not prod.done():
                self.cancel_event.set()
                prod.cancel()
            await asyncio.gather(prod, return_exceptions=True)

    async def run(
        self, cases: Iterable[TestCase], on_result: ResultCallback | None = None
    ) -> SummaryBuilder:
        summary = SummaryBuilder()
        async for result in self.stream(cases):
            summary.add(result)
            if on_result is not None:
                maybe = on_result(result)
                if asyncio.iscoroutine(maybe):
                    await maybe
        return summary
