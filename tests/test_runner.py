import asyncio

import pytest

from evalforge.core.models import (
    CaseStatus,
    Completion,
    CompletionRequest,
    ModelConfig,
    ModelPricing,
    ProviderSpec,
    RunSettings,
    TestCase,
)
from evalforge.engine.prompt import build_messages
from evalforge.engine.runner import ExperimentRunner
from evalforge.errors import ConfigurationError
from evalforge.evaluators.deterministic import Contains, ExactMatch
from evalforge.providers.base import Provider
from evalforge.providers.registry import build_provider


def cases(n=5):
    return [
        TestCase(id=f"c{i}", input={"prompt": f"q{i}"}, expected_output=f"a{i}") for i in range(n)
    ]


def mock(**options):
    return build_provider(ProviderSpec(name="mock", type="mock", options=options))


MODEL = ModelConfig(name="m", provider="mock", model="mock-1")


def test_prompt_template_and_no_expected_leak():
    case = TestCase(
        id="x", input={"q": "Hi", "lang": "fr"}, expected_output="SECRET-ANSWER", context=["ctx-a"]
    )
    model = MODEL.model_copy(
        update={
            "system_prompt": "Reply in {{input.lang}}",
            "prompt_template": "{{input.q}}\nContext: {{context}}",
        }
    )
    msgs = build_messages(case, model)
    assert msgs[0].content == "Reply in fr"
    assert "ctx-a" in msgs[1].content
    assert all("SECRET-ANSWER" not in m.content for m in msgs)
    with pytest.raises(ConfigurationError):
        build_messages(case, MODEL.model_copy(update={"prompt_template": "{{expected_output}}"}))


def test_structured_messages_input():
    case = TestCase(
        id="x",
        input={
            "messages": [
                {"role": "user", "content": "a"},
                {"role": "assistant", "content": "b"},
                {"role": "user", "content": "c"},
            ]
        },
    )
    msgs = build_messages(case, MODEL)
    assert [m.role for m in msgs] == ["user", "assistant", "user"]


async def test_run_streams_and_aggregates():
    provider = mock(behavior="echo")
    runner = ExperimentRunner(
        provider=provider,
        model=MODEL,
        evaluators=[Contains("q")],
        settings=RunSettings(concurrency=2),
    )
    seen = []
    summary = (await runner.run(cases(6), on_result=seen.append)).build()
    assert len(seen) == 6 and summary.total_cases == 6 and summary.passed == 6
    assert summary.metrics["contains"].pass_rate == 1.0
    assert summary.latency_p95_ms is not None and summary.input_tokens > 0


async def test_partial_failure_and_non_retryable_errors():
    provider = mock(behavior="echo", fail_on="q3")
    runner = ExperimentRunner(
        provider=provider,
        model=MODEL,
        evaluators=[ExactMatch()],
        settings=RunSettings(max_retries=3, backoff_base_s=0),
    )
    results = [r async for r in runner.stream(cases(5))]
    by_id = {r.case_id: r for r in results}
    assert by_id["c3"].status == CaseStatus.ERROR and by_id["c3"].retries == 0
    assert by_id["c0"].status == CaseStatus.FAIL  # echo "q0" != "a0"


async def test_retry_on_transient_errors():
    runner = ExperimentRunner(
        provider=mock(behavior="echo", transient_failures=2),
        model=MODEL,
        evaluators=[],
        settings=RunSettings(max_retries=2, backoff_base_s=0),
    )
    res = await runner.run_case(cases(1)[0])
    assert res.status == CaseStatus.PASS and res.retries == 2

    runner = ExperimentRunner(
        provider=mock(behavior="echo", transient_failures=5),
        model=MODEL,
        evaluators=[],
        settings=RunSettings(max_retries=1, backoff_base_s=0),
    )
    res = await runner.run_case(cases(1)[0])
    assert res.status == CaseStatus.ERROR and res.retries == 1


class SlowProvider(Provider):
    type = "slow"

    def __init__(self):
        super().__init__(ProviderSpec(name="slow", type="mock"))
        self.in_flight = 0
        self.max_in_flight = 0

    async def complete(self, request: CompletionRequest) -> Completion:
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(0.05 if "slow" not in request.messages[-1].content else 5)
            return Completion(text="ok", latency_ms=50)
        finally:
            self.in_flight -= 1


async def test_concurrency_is_bounded():
    p = SlowProvider()
    runner = ExperimentRunner(
        provider=p, model=MODEL, evaluators=[], settings=RunSettings(concurrency=3)
    )
    await runner.run(cases(12))
    assert p.max_in_flight <= 3


async def test_timeout_marks_case_error():
    p = SlowProvider()
    runner = ExperimentRunner(
        provider=p, model=MODEL, evaluators=[], settings=RunSettings(timeout_s=0.2, max_retries=0)
    )
    res = await runner.run_case(TestCase(id="s", input={"prompt": "slow"}))
    assert res.status == CaseStatus.ERROR and res.error_type == "ProviderTimeoutError"


async def test_cancellation_stops_early():
    p = SlowProvider()
    runner = ExperimentRunner(
        provider=p, model=MODEL, evaluators=[], settings=RunSettings(concurrency=1)
    )
    done = []

    async def on_result(r):
        done.append(r)
        if len(done) == 2:
            runner.cancel()

    await runner.run(cases(20), on_result=on_result)
    assert 2 <= len(done) < 20


async def test_cost_estimate_uses_pricing_and_privacy_mode():
    model = MODEL.model_copy(
        update={"pricing": ModelPricing(input_per_million=1_000_000, output_per_million=0)}
    )
    runner = ExperimentRunner(
        provider=mock(behavior="echo"),
        model=model,
        evaluators=[],
        settings=RunSettings(store_raw_io=False),
    )
    res = await runner.run_case(cases(1)[0])
    assert res.cost_usd == res.usage.input_tokens
    assert res.output is None and res.input is None
