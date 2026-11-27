import json

import pytest

from evalforge import EvalForge, LocalEvalForge, QualityGates, TestCase
from evalforge.errors import ConfigurationError, NotFoundError, SecurityScanNotAuthorizedError
from evalforge.metrics import AnswerRelevance, Contains, ExactMatch, evaluator
from evalforge.sdk.config import load_config


@pytest.fixture
def forge(tmp_path):
    f = EvalForge(project="sdk-app", home=tmp_path / "home")
    assert isinstance(f, LocalEvalForge)
    f.add_provider(
        "mock",
        "mock",
        options={"rules": [{"match": "france", "response": "Paris"}], "default": "unknown"},
    )
    f.add_provider("bad", "mock", options={"default": "unknown"})
    f.add_model("good", provider="mock", model="mock-good")
    f.add_model("bad", provider="bad", model="mock-bad")
    f.create_dataset(
        "geo",
        [
            {"id": "fr", "input": "Capital of France?", "expected_output": "Paris"},
            TestCase(id="es", input={"prompt": "Capital of Spain?"}, expected_output="unknown"),
        ],
    )
    yield f
    f.close()


def test_local_mode_needs_no_credentials_and_evaluates(forge):
    run = forge.evaluate("geo", "good", [ExactMatch(), AnswerRelevance()])
    s = run.summary()
    assert s.total_cases == 2 and s.metrics["exact_match"].pass_rate == 1.0
    assert "exact_match" in str(s) and run.status == "completed"
    assert {r.case_id for r in run.results()} == {"fr", "es"}


def test_string_and_dict_evaluators_and_custom_function(forge):
    @evaluator(threshold=1.0)
    def short(ctx):
        return len(ctx.output) < 20

    run = forge.evaluate("geo", "good", ["not_empty", {"type": "contains"}, short])
    assert set(run.summary().metrics) == {"not_empty", "contains", "short"}


def test_arena_pins_dataset_version_and_groups(forge):
    runs = forge.arena("geo", ["good", "bad"], [ExactMatch()])
    data = [r.refresh() for r in runs]
    assert data[0]["group_id"] == data[1]["group_id"]
    assert data[0]["dataset_version_id"] == data[1]["dataset_version_id"]
    assert data[0]["summary"]["pass_rate"] > data[1]["summary"]["pass_rate"]


def test_compare_gates_regressions_and_reports(forge):
    forge.evaluate("geo", "good", [ExactMatch()])
    bad = forge.evaluate("geo", "bad", [ExactMatch()])
    report = forge.compare("previous", "latest")
    assert report.regressed and [c.case_id for c in report.new_failures] == ["fr"]
    gate = bad.check(QualityGates(minimum_pass_rate=0.9))
    assert not gate.passed and bad.refresh()["gate_passed"] is False
    saved = forge.save_regressions("latest", baseline="previous", suite="geo")
    assert saved[0]["case_id"] == "fr" and saved[0]["baseline_output"] == "Paris"
    reg = forge.run_regression_suite("good", suite="geo", evaluators=[ExactMatch()])
    assert reg.summary().passed == 1
    md = forge.export_comparison(report)
    assert "New failures (1)" in md
    assert json.loads(forge.export_report(bad.id, "json"))["id"] == bad.id
    assert "<pre>" in forge.export_report(bad.id, "html")


def test_dataset_versions_and_export(forge):
    forge.create_dataset("geo", [{"id": "fr", "input": "Capital of France?"}])
    versions = forge.dataset_versions("geo")
    assert [v["version"] for v in versions] == [1, 2]
    assert len(forge.dataset_cases("geo", version=1)) == 2
    assert forge.export_dataset("geo").count("\n") == 1


def test_security_requires_authorization(forge):
    with pytest.raises(SecurityScanNotAuthorizedError):
        forge.security_scan("good", ["prompt_injection"])
    scan_id, summary = forge.security_scan("good", ["prompt_injection"], authorized=True)
    assert summary.total == 4 and forge.security.get(scan_id)["authorized_by"] == "sdk"


def test_tracer_persists_to_project(forge):
    tracer = forge.tracer()
    with tracer.trace("agent") as t, t.tool("lookup"):
        pass
    items, total = forge.traces.list(forge.project_id)
    assert total == 1 and items[0]["tool_calls"] == 1


def test_errors_are_meaningful(forge, tmp_path):
    with pytest.raises(NotFoundError):
        forge.evaluate("missing-dataset", "good", [ExactMatch()])
    with pytest.raises(NotFoundError):
        forge.evaluate("geo", "missing-model", [ExactMatch()])
    with pytest.raises(ConfigurationError, match="base_url"):
        EvalForge(project="x", api_key="efk_123")
    with pytest.raises(ConfigurationError):
        forge.create_dataset("nothing")


async def test_async_api_inside_event_loop(forge):
    with pytest.raises(RuntimeError, match="aevaluate"):
        forge.evaluate("geo", "good", [Contains()])
    run = await forge.aevaluate("geo", "good", [Contains()])
    assert run.summary().total_cases == 2


def test_config_file_sync(tmp_path):
    (tmp_path / "data.jsonl").write_text('{"id": "a", "input": "hi", "expected_output": "hi"}\n')
    (tmp_path / "evalforge.yaml").write_text(
        "project: cfg-app\n"
        "providers: [{name: m, type: mock, options: {behavior: echo}}]\n"
        "models: [{name: echo, provider: m, model: echo-1}]\n"
        "datasets: [{name: d, path: data.jsonl}]\n"
        "quality_gates: {minimum_pass_rate: 1.0}\n"
    )
    cfg = load_config(tmp_path / "evalforge.yaml")
    forge = LocalEvalForge.from_config(cfg, home=tmp_path / "h")
    run = forge.evaluate("d", "echo", [ExactMatch()])
    assert run.check(cfg.quality_gates).passed
    (tmp_path / "bad.yaml").write_text(
        "project: x\nmodels: [{name: a, provider: nope, model: m}]\n"
    )
    with pytest.raises(ConfigurationError, match="unknown provider"):
        load_config(tmp_path / "bad.yaml")


def test_context_manager_closes(tmp_path):
    with LocalEvalForge("ctx", home=tmp_path / "h") as f:
        assert f.info()["slug"] == "ctx"
