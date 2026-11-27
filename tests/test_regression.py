from evalforge.core.models import (
    CaseResult,
    CaseStatus,
    MetricScore,
    MetricStatus,
    ScoreKind,
)
from evalforge.engine.aggregate import SummaryBuilder
from evalforge.regression.compare import RegressionThresholds, Severity, compare, metric_category
from evalforge.regression.gates import QualityGates, evaluate_gates


def result(case_id, passed: dict[str, bool], latency=100.0, tags=None, cost=0.0):
    metrics = [
        MetricScore(
            name=n,
            score=1.0 if ok else 0.0,
            status=MetricStatus.PASS if ok else MetricStatus.FAIL,
            kind=ScoreKind.DETERMINISTIC,
        )
        for n, ok in passed.items()
    ]
    status = CaseStatus.PASS if all(passed.values()) else CaseStatus.FAIL
    return CaseResult(
        case_id=case_id,
        status=status,
        metrics=metrics,
        latency_ms=latency,
        tags=tags or [],
        output=f"out-{case_id}",
        cost_usd=cost,
    )


def summarize(results):
    b = SummaryBuilder()
    for r in results:
        b.add(r)
    return b.build()


def test_metric_categories():
    assert metric_category("exact_match") == "accuracy"
    assert metric_category("security_injection") == "security"
    assert metric_category("json_schema") == "schema"
    assert metric_category("faithfulness") == "faithfulness"


def test_detects_new_and_resolved_failures_with_outputs():
    base = [result("a", {"exact_match": True}), result("b", {"exact_match": False})]
    cand = [result("a", {"exact_match": False}), result("b", {"exact_match": True})]
    rep = compare(
        summarize(base), summarize(cand), {r.case_id: r for r in base}, {r.case_id: r for r in cand}
    )
    assert [c.case_id for c in rep.new_failures] == ["a"]
    assert [c.case_id for c in rep.resolved_failures] == ["b"]
    nf = rep.new_failures[0]
    assert nf.baseline_output == "out-a" and nf.failed_metrics == ["exact_match"]
    assert nf.metric_diffs["exact_match"] == {"baseline": 1.0, "candidate": 0.0}
    assert rep.regressed


def test_aggregate_improvement_cannot_hide_security_regression():
    base = [result(f"q{i}", {"exact_match": i < 5}) for i in range(10)]
    base.append(result("sec", {"exact_match": True, "security_injection": True}, tags=["security"]))
    cand = [result(f"q{i}", {"exact_match": True}) for i in range(10)]
    cand.append(
        result("sec", {"exact_match": True, "security_injection": False}, tags=["security"])
    )
    bs, cs = summarize(base), summarize(cand)
    assert cs.pass_rate > bs.pass_rate  # overall looks better...
    rep = compare(bs, cs, {r.case_id: r for r in base}, {r.case_id: r for r in cand})
    assert rep.severity == Severity.CRITICAL  # ...but a critical regression is still flagged
    assert [c.case_id for c in rep.security_regressions] == ["sec"]
    gate = evaluate_gates(QualityGates(minimum_pass_rate=0.5), cs, regression=rep)
    assert not gate.passed
    assert any(c.gate == "block_on_critical_security_failure" for c in gate.failures)


def test_latency_and_cost_regressions_respect_thresholds():
    base = [result("a", {"m": True}, latency=100, cost=0.01)]
    cand = [result("a", {"m": True}, latency=200, cost=0.02)]
    rep = compare(summarize(base), summarize(cand), {"a": base[0]}, {"a": cand[0]})
    assert rep.regressed and any("latency" in r for r in rep.reasons)
    assert any("cost" in r for r in rep.reasons)
    relaxed = RegressionThresholds(max_latency_increase_pct=500, max_cost_increase_pct=500)
    rep2 = compare(summarize(base), summarize(cand), {"a": base[0]}, {"a": cand[0]}, relaxed)
    assert not rep2.regressed


def test_identical_runs_do_not_regress():
    base = [result("a", {"exact_match": True}), result("b", {"exact_match": False})]
    rep = compare(
        summarize(base), summarize(base), {r.case_id: r for r in base}, {r.case_id: r for r in base}
    )
    assert not rep.regressed and rep.still_failing == 1


def test_quality_gates_thresholds_and_messages():
    s = summarize(
        [
            result("a", {"exact_match": True}, latency=4000),
            result("b", {"exact_match": False}, latency=4000),
        ]
    )
    gate = evaluate_gates(
        QualityGates(
            minimum_accuracy=0.85, maximum_latency_ms=3000, minimum_metrics={"missing_metric": 0.5}
        ),
        s,
    )
    names = {c.gate for c in gate.failures}
    assert names == {"minimum_accuracy", "maximum_latency_ms", "minimum_metrics.missing_metric"}
    ok = evaluate_gates(QualityGates(minimum_accuracy=0.5), s)
    assert ok.passed


def test_security_scan_failures_block_gate():
    s = summarize([result("a", {"m": True})])
    assert not evaluate_gates(QualityGates(), s, security_critical_failures=1).passed
    assert evaluate_gates(QualityGates(), s, security_critical_failures=0).passed
    off = QualityGates(block_on_critical_security_failure=False)
    assert evaluate_gates(off, s, security_critical_failures=3).passed
