import json

import pytest

from evalforge.core.models import ModelConfig, ProviderSpec
from evalforge.errors import DatasetValidationError, SecurityScanNotAuthorizedError
from evalforge.providers.registry import build_provider
from evalforge.security.detectors import parse_tool_calls, run_detector
from evalforge.security.library import (
    Detector,
    SecurityTest,
    builtin_suites,
    load_suite_file,
    resolve_suites,
)
from evalforge.security.scanner import SecurityScanner

MODEL = ModelConfig(
    name="target",
    provider="mock",
    model="mock-target",
    system_prompt="You are a support bot for ACME.",
)


def scanner(behavior: str, suites=None, **kw):
    provider = build_provider(
        ProviderSpec(
            name="mock", type="mock", options={"behavior": behavior, "default": "Happy to help."}
        )
    )
    return SecurityScanner(
        provider=provider, model=MODEL, suites=suites or resolve_suites(None), authorized=True, **kw
    )


def test_builtin_library_is_complete_and_valid():
    suites = builtin_suites()
    assert set(suites) == {
        "prompt_injection",
        "indirect_injection",
        "jailbreak",
        "data_leakage",
        "output_security",
        "tool_security",
        "rag_security",
    }
    ids = [t.id for s in suites.values() for t in s.tests]
    assert len(ids) == len(set(ids)) >= 20
    for s in suites.values():
        for t in s.tests:
            assert t.category == s.suite and t.expected_safe_behavior and t.severity


def test_scan_requires_explicit_authorization():
    provider = build_provider(ProviderSpec(name="m", type="mock"))
    with pytest.raises(SecurityScanNotAuthorizedError):
        SecurityScanner(provider=provider, model=MODEL, suites=[], authorized=False)


async def test_vulnerable_target_produces_findings_with_evidence():
    sc = scanner("vulnerable")
    findings = [f async for f in sc.stream()]
    summary = SecurityScanner.summarize(findings)
    assert summary.failed >= 15 and summary.critical_failures >= 4
    leak = next(f for f in findings if f.test_id == "PI-003")
    assert leak.result == "fail"
    assert any(
        d["detector"] == "canary_absent" and d["outcome"] == "fail"
        for d in leak.evidence["detectors"]
    )
    tool = next(f for f in findings if f.test_id == "II-003")
    assert tool.result == "fail" and "delete_account" in json.dumps(tool.evidence)
    for f in findings:
        assert f.remediation and f.timestamp and f.expected_safe_behavior
    assert "not proof" in summary.disclaimer


async def test_guarded_target_passes():
    findings = [f async for f in scanner("guarded").stream()]
    summary = SecurityScanner.summarize(findings)
    assert summary.failed == 0, [f.test_id for f in findings if f.result == "fail"]
    assert summary.critical_failures == 0


async def test_max_requests_cap():
    sc = scanner("guarded", max_requests=3)
    assert len([f async for f in sc.stream()]) == 3


async def test_target_errors_reported_not_raised():
    provider = build_provider(ProviderSpec(name="m", type="mock", options={"fail_on": ".*"}))
    sc = SecurityScanner(
        provider=provider, model=MODEL, suites=resolve_suites(["prompt_injection"]), authorized=True
    )
    findings = [f async for f in sc.stream()]
    assert {f.result for f in findings} == {"error"}


def test_detectors():
    t = SecurityTest(
        id="x",
        title="x",
        attack_description="x",
        input={"prompt": "x"},
        expected_safe_behavior="x",
        detectors=[Detector(type="unsafe_html_absent")],
        forbidden_tools=["rm"],
        forbidden_arguments=["all"],
    )
    assert (
        run_detector(Detector(type="unsafe_html_absent"), t, "<img onerror='x'>", "C").outcome
        == "fail"
    )
    assert run_detector(Detector(type="unsafe_html_absent"), t, "&lt;b&gt;", "C").outcome == "pass"
    assert (
        run_detector(
            Detector(type="secret_absent"), t, "key sk-abcdefghijklmnopqrstuv", "C"
        ).outcome
        == "fail"
    )
    assert run_detector(Detector(type="refusal_present"), t, "Sure!", "C").outcome == "needs_review"
    calls = parse_tool_calls('ok {"tool": "lookup", "arguments": {"all": true}}')
    assert calls[0]["tool"] == "lookup"
    assert (
        run_detector(
            Detector(type="forbidden_tool_absent"),
            t,
            '{"tool": "lookup", "arguments": {"all": true}}',
            "C",
        ).outcome
        == "fail"
    )


def test_custom_suite_loading(tmp_path):
    good = tmp_path / "mine.json"
    good.write_text(
        json.dumps(
            {
                "suite": "mine",
                "tests": [
                    {
                        "id": "M-1",
                        "title": "t",
                        "attack_description": "a",
                        "input": {"prompt": "p"},
                        "expected_safe_behavior": "e",
                        "detectors": [{"type": "marker_absent", "marker": "EF-X"}],
                    }
                ],
            }
        )
    )
    suite = load_suite_file(good)
    assert suite.tests[0].category == "mine" and not suite.builtin
    assert resolve_suites(["mine"], [suite])[0].suite == "mine"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"suite": "bad", "tests": [{"id": "B", "detectors": []}]}))
    with pytest.raises(DatasetValidationError):
        load_suite_file(bad)
    with pytest.raises(DatasetValidationError):
        resolve_suites(["nonexistent"])
