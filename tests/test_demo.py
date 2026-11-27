import json

from typer.testing import CliRunner

from evalforge.cli.main import app
from evalforge.demo.scenarios import run_all_sync


def test_all_demo_scenarios_produce_expected_outcomes(tmp_path):
    results = {r.key: r for r in run_all_sync(tmp_path / "demo")}
    assert all(r.passed_expectation for r in results.values()), {
        k: r.details for k, r in results.items() if not r.passed_expectation
    }
    assert results["B"].details["severity"] == "critical"
    assert "other_customer" in results["B"].details["security_regressions"]
    assert results["D"].details["v3_regression_suite"]["failed"] == 0
    assert results["E"].details["gate_passed"] is False
    assert results["extras"].details["traces_recorded"] == 4


def test_demo_cli_single_scenario(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    res = CliRunner().invoke(app, ["--json", "demo", "--scenario", "C", "--dir", "d"])
    assert res.exit_code == 0, res.output
    keys = [r["key"] for r in json.loads(res.output)]
    assert keys == ["C", "extras"]
    assert (tmp_path / "d" / "evalforge.yaml").exists()
