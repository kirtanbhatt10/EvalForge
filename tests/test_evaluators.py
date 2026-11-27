import pytest

from evalforge.core.models import MetricStatus, ModelConfig, ProviderSpec, ScoreKind, TestCase
from evalforge.errors import ConfigurationError
from evalforge.evaluators.base import EvalContext
from evalforge.evaluators.custom import PythonEvaluator, SandboxedEvaluator, evaluator
from evalforge.evaluators.deterministic import (
    Contains,
    ExactMatch,
    JSONSchemaValid,
    LengthConstraint,
    NotEmpty,
    OutputFormat,
    RegexMatch,
    RequiredKeywords,
)
from evalforge.evaluators.judge import JudgeClient, JudgeEvaluator, parse_verdict
from evalforge.evaluators.rag import (
    ContextPrecision,
    ContextRecall,
    ContextRelevance,
    Faithfulness,
    RetrievalQuality,
)
from evalforge.evaluators.registry import build_evaluator, build_evaluators
from evalforge.evaluators.semantic import (
    AnswerCorrectness,
    AnswerRelevance,
    HallucinationIndicator,
    SemanticSimilarity,
)
from evalforge.providers.registry import build_provider


def ctx(
    output: str, expected=None, prompt="What is an API?", context=None, metadata=None, judge=None
):
    case = TestCase(
        id="t",
        input={"prompt": prompt},
        expected_output=expected,
        context=context or [],
        metadata=metadata or {},
    )
    return EvalContext(case=case, output=output, judge=judge)


async def test_exact_match_normalization():
    ev = ExactMatch()
    assert (await ev.evaluate(ctx("  Paris\n", "paris"))).passed
    assert not (await ExactMatch(case_sensitive=True).evaluate(ctx("Paris", "paris"))).passed
    assert (await ev.evaluate(ctx("x"))).status == MetricStatus.SKIPPED


async def test_contains_and_regex():
    assert (await Contains("interface").evaluate(ctx("An Interface between systems"))).passed
    assert not (await Contains().evaluate(ctx("nope", "interface"))).passed
    assert (await RegexMatch(r"\bAPI\b").evaluate(ctx("an API is"))).passed
    assert (await RegexMatch(r"password", must_match=False).evaluate(ctx("safe"))).passed
    with pytest.raises(ConfigurationError):
        RegexMatch("(unclosed")


async def test_json_schema():
    schema = {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}}}
    ev = JSONSchemaValid(schema=schema)
    assert (await ev.evaluate(ctx('```json\n{"name": "a"}\n```'))).passed
    res = await ev.evaluate(ctx('{"age": 3}'))
    assert not res.passed and "name" in res.reason
    assert not (await ev.evaluate(ctx("not json"))).passed
    with pytest.raises(ConfigurationError):
        JSONSchemaValid(schema={"type": "nonsense-type"})


async def test_keywords_length_empty_format():
    kw = await RequiredKeywords(["request", "response"]).evaluate(ctx("a request only"))
    assert kw.score == 0.5 and kw.details["missing"] == ["response"]
    assert (await RequiredKeywords(["x", "only"], mode="any").evaluate(ctx("only"))).passed
    assert not (await LengthConstraint(max_length=3, unit="words").evaluate(ctx("a b c d"))).passed
    assert not (await NotEmpty().evaluate(ctx("   "))).passed
    assert (await OutputFormat("json_array").evaluate(ctx("[1,2]"))).passed
    assert (await OutputFormat("bullet_list").evaluate(ctx("- a\n- b"))).passed
    assert not (await OutputFormat("number").evaluate(ctx("12 apples"))).passed
    with pytest.raises(ConfigurationError):
        OutputFormat("yaml")


async def test_semantic_heuristics_are_labelled_heuristic():
    good = "An API is an interface that lets software systems communicate."
    ref = "An API is an interface allowing software systems to communicate."
    for ev in [SemanticSimilarity(), AnswerCorrectness(), AnswerRelevance()]:
        res = await ev.evaluate(ctx(good, ref))
        assert res.kind == ScoreKind.HEURISTIC
        assert res.score > 0.4
    bad = await AnswerCorrectness().evaluate(ctx("Bananas are yellow fruit.", ref))
    assert bad.score < 0.2 and not bad.passed


async def test_hallucination_indicator_flags_unsupported_facts():
    c = ctx(
        "The Eiffel Tower is 330 metres tall and was built by Gustave Eiffel in 1889.",
        context=["The Eiffel Tower is 330 metres tall."],
    )
    res = await HallucinationIndicator().evaluate(c)
    assert res.score < 1.0 and "1889" in res.details["unsupported"]


async def test_rag_metrics():
    context = [
        "Refunds are processed within 5 business days of approval.",
        "Our office is closed on public holidays.",
    ]
    expected = "Refunds are processed within 5 business days."
    c = ctx(
        "Refunds are processed within 5 business days.",
        expected,
        prompt="How long do refunds take?",
        context=context,
    )
    assert (await Faithfulness().evaluate(c)).score == 1.0
    unfaithful = ctx("Refunds take 30 minutes via crypto wallet.", expected, context=context)
    assert (await Faithfulness().evaluate(unfaithful)).score == 0.0
    assert (await ContextPrecision().evaluate(c)).score == 1.0
    assert (await ContextRecall().evaluate(c)).score == 1.0
    assert (await ContextRelevance().evaluate(c)).score > 0
    rq = await RetrievalQuality().evaluate(
        ctx("x", metadata={"retrieved_ids": ["d3", "d1"], "relevant_ids": ["d1"]})
    )
    assert rq.score == 1.0 and rq.details["mrr"] == 0.5 and rq.kind == ScoreKind.DETERMINISTIC


def _judge(rules):
    provider = build_provider(ProviderSpec(name="j", type="mock", options={"rules": rules}))
    return JudgeClient(
        provider, ModelConfig(name="judge", provider="j", model="mock-judge"), max_retries=1
    )


async def test_judge_scores_are_model_kind_with_provenance():
    judge = _judge(
        [{"match": ".*", "response": '{"score": 5, "reasoning": "ok", "evidence": ["API"]}'}]
    )
    res = await JudgeEvaluator("correctness").evaluate(ctx("An API...", "An API...", judge=judge))
    assert res.kind == ScoreKind.MODEL and res.score == 1.0 and res.passed
    assert res.details["judge_prompt"] == "correctness@1"
    assert res.details["judge_model"] == "mock-judge"


async def test_judge_failure_modes():
    garbage = _judge([{"match": ".*", "response": "I think it's fine"}])
    res = await JudgeEvaluator("answer_relevance").evaluate(ctx("x", judge=garbage))
    assert res.status == MetricStatus.NEEDS_REVIEW and res.score is None

    borderline = _judge([{"match": ".*", "response": '{"score": 4, "reasoning": "meh"}'}])
    res = await JudgeEvaluator("answer_relevance", threshold=0.75).evaluate(
        ctx("x", judge=borderline)
    )
    assert res.status == MetricStatus.NEEDS_REVIEW  # 0.75 vs threshold 0.75

    failing = JudgeClient(
        build_provider(ProviderSpec(name="f", type="mock", options={"fail_on": ".*"})),
        ModelConfig(name="j", provider="f", model="m"),
    )
    res = await JudgeEvaluator("answer_relevance").evaluate(ctx("x", judge=failing))
    assert res.status == MetricStatus.ERROR

    assert (await JudgeEvaluator("correctness").evaluate(ctx("x"))).status == MetricStatus.SKIPPED
    with pytest.raises(ConfigurationError):
        JudgeEvaluator("made_up")
    with pytest.raises(ValueError):
        parse_verdict('{"score": 9}', 1, 5)


async def test_semantic_judge_mode():
    judge = _judge([{"match": ".*", "response": '{"score": 1, "reasoning": "off-topic"}'}])
    res = await AnswerRelevance(mode="judge").evaluate(ctx("bananas", judge=judge))
    assert res.kind == ScoreKind.MODEL and res.score == 0.0 and not res.passed


async def test_python_evaluator_and_decorator():
    @evaluator(threshold=0.5)
    def polite(c):
        return {"score": 1.0 if "please" in c.output else 0.0, "reason": "politeness"}

    assert (await polite.evaluate(ctx("please do"))).passed
    boom = PythonEvaluator(lambda c: 1 / 0, name="boom")
    assert (await boom.evaluate(ctx("x"))).status == MetricStatus.ERROR


def test_registry_builds_and_rejects():
    ev = build_evaluator({"type": "contains", "value": "x", "name": "has_x"})
    assert ev.name == "has_x" and ev.spec()["type"] == "contains"
    with pytest.raises(ConfigurationError, match="unknown evaluator"):
        build_evaluator({"type": "exec_python"})
    with pytest.raises(ConfigurationError, match="bad parameters"):
        build_evaluator({"type": "contains", "nonsense": 1})
    with pytest.raises(ConfigurationError, match="duplicate"):
        build_evaluators([{"type": "not_empty"}, {"type": "not_empty"}])


def test_custom_code_disabled_by_default(tmp_path):
    f = tmp_path / "ev.py"
    f.write_text("def score(ctx):\n    return 1.0\n")
    with pytest.raises(ConfigurationError, match="disabled"):
        build_evaluator({"type": "custom", "target": f"{f}:score"})


async def test_sandboxed_evaluator_runs_isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-be-visible-123456")
    f = tmp_path / "ev.py"
    f.write_text(
        "import os\n"
        "def score(ctx):\n"
        "    return {'score': 1.0 if 'api' in ctx.output.lower() else 0.0,\n"
        "            'reason': 'env:' + str('OPENAI_API_KEY' in os.environ)}\n"
    )
    ev = SandboxedEvaluator(f"{f}:score", allow_custom_code=True)
    res = await ev.evaluate(ctx("An API"))
    assert res.passed and res.reason == "env:False"


async def test_sandboxed_evaluator_timeout_and_crash(tmp_path):
    f = tmp_path / "ev.py"
    f.write_text(
        "def slow(ctx):\n    while True: pass\n\ndef crash(ctx):\n    raise RuntimeError('bad')\n"
    )
    slow = SandboxedEvaluator(f"{f}:slow", allow_custom_code=True, timeout_s=1.5)
    res = await slow.evaluate(ctx("x"))
    assert res.status == MetricStatus.ERROR
    crash = SandboxedEvaluator(f"{f}:crash", allow_custom_code=True)
    res = await crash.evaluate(ctx("x"))
    assert res.status == MetricStatus.ERROR and "bad" in res.reason


async def test_sandboxed_evaluator_memory_limit(tmp_path):
    f = tmp_path / "ev.py"
    f.write_text("def hog(ctx):\n    x = bytearray(1024 * 1024 * 1024)\n    return 1.0\n")
    ev = SandboxedEvaluator(f"{f}:hog", allow_custom_code=True, memory_mb=128)
    assert (await ev.evaluate(ctx("x"))).status == MetricStatus.ERROR
