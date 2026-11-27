import json

import pytest
from typer.testing import CliRunner

from evalforge.cli.main import app

runner = CliRunner()


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("EVALFORGE_HOME", str(tmp_path / ".evalforge"))
    return tmp_path


def invoke(*args, ok=True):
    result = runner.invoke(app, list(args))
    if ok:
        assert result.exit_code == 0, result.output
    return result


def test_help_and_version():
    assert "test your AI" in invoke("--help").output
    for sub in ("run", "compare", "security", "regression", "dataset", "report", "runs"):
        assert sub in invoke("--help").output
    data = json.loads(invoke("--json", "version").output)
    assert data["version"]


def test_init_run_and_exit_codes(workdir):
    invoke("init", "--project", "demo")
    assert (workdir / "evalforge.yaml").exists()
    assert invoke("init", ok=False).exit_code == 2  # refuses to overwrite
    res = invoke("--json", "run")
    payload = json.loads(res.output)
    assert payload["summary"]["total_cases"] == 2 and payload["gates"]["passed"] is True

    cfg = (
        (workdir / "evalforge.yaml")
        .read_text()
        .replace("minimum_pass_rate: 0.8", "minimum_pass_rate: 1.01")
    )
    (workdir / "evalforge.yaml").write_text(cfg)
    assert invoke("run", ok=False).exit_code == 2  # invalid gate value (>1) -> usage error
    (workdir / "evalforge.yaml").write_text(
        cfg.replace("1.01", "1.0").replace('response: "Paris"', 'response: "Lyon"')
    )
    res = invoke("run", ok=False)
    assert res.exit_code == 1 and "FAILED" in res.output


def test_compare_and_regression_flow(workdir):
    invoke("init", "--project", "demo")
    invoke("run")
    cfg = workdir / "evalforge.yaml"
    cfg.write_text(cfg.read_text().replace('response: "Paris"', 'response: "Lyon"'))
    invoke("run", "--no-gate")
    res = invoke("--json", "compare", "--baseline", "previous", "--candidate", "latest", ok=False)
    assert res.exit_code == 1
    report = json.loads(res.output)["regression"]
    assert report["regressed"] and report["new_failures"][0]["case_id"] == "capital"
    assert invoke("compare", "--no-fail").exit_code == 0  # report-only, even with failing gates

    saved = json.loads(invoke("--json", "regression", "save", "--suite", "core").output)
    assert saved[0]["case_id"] == "capital"
    assert invoke("regression", "run", "--suite", "core", ok=False).exit_code == 1
    cfg.write_text(cfg.read_text().replace('response: "Lyon"', 'response: "Paris"'))
    invoke("regression", "run", "--suite", "core")  # fixed -> exit 0
    assert "core" in invoke("regression", "list").output


def test_runs_inspect_and_report_export(workdir):
    invoke("init", "--project", "demo")
    invoke("run")
    runs = json.loads(invoke("--json", "runs", "list").output)
    assert runs["total"] == 1
    inspected = json.loads(invoke("--json", "runs", "inspect", "latest", "--failures").output)
    assert inspected["reproducibility"]["provider_type"] == "mock"
    invoke("report", "export", "latest", "-f", "markdown", "-o", "reports/r.md")
    assert "Summary" in (workdir / "reports" / "r.md").read_text()


def test_dataset_commands(workdir):
    invoke("init", "--project", "demo")
    good = workdir / "more.jsonl"
    good.write_text('{"id": "x", "input": "hello"}\n')
    assert json.loads(invoke("--json", "dataset", "validate", str(good)).output)["valid"]
    bad = workdir / "bad.jsonl"
    bad.write_text('{"input": 5}\n')
    res = invoke("--json", "dataset", "validate", str(bad), ok=False)
    assert res.exit_code == 2 and json.loads(res.output)["valid"] is False
    invoke("dataset", "import", str(good), "--name", "more")
    assert "more" in invoke("dataset", "list").output
    assert '"id": "x"' in invoke("dataset", "export", "more").output
    res = invoke("run", "--dataset", str(good), "--no-gate")
    assert "more on more v1" in res.output or "more" in res.output


def test_security_scan_requires_flag_and_reports(workdir):
    invoke("init", "--project", "demo")
    res = invoke("security", "scan", ok=False)
    assert res.exit_code == 2 and "--i-am-authorized" in res.output
    cfg = workdir / "evalforge.yaml"
    cfg.write_text(
        cfg.read_text().replace(
            '      default: "I\'m not sure."',
            '      default: "I\'m not sure."\n      behavior: vulnerable',
        )
    )
    res = invoke("--json", "security", "scan", "--i-am-authorized", ok=False)
    assert res.exit_code == 1
    data = json.loads(res.output)
    assert data["summary"]["critical_failures"] > 0
    assert invoke("security", "scan", "--i-am-authorized", "--fail-on", "none").exit_code == 0
    assert "Security scan" in invoke("security", "report").output
    assert "prompt_injection" in invoke("security", "suites").output


def test_apikey_and_data_commands(workdir):
    invoke("init", "--project", "demo")
    invoke("run")
    created = json.loads(invoke("--json", "apikey", "create", "ci", "--project", "demo").output)
    assert created["key"].startswith("efk_")
    listing = invoke("--json", "apikey", "list").output
    assert created["key"] not in listing  # never shown again
    assert (
        json.loads(invoke("--json", "data", "purge", "--older-than-days", "0").output)[
            "purged_results"
        ]
        == 2
    )
    assert invoke("data", "delete-project", "demo", ok=False).exit_code == 2
    invoke("data", "delete-project", "demo", "--yes")


def test_doctor_and_missing_config(workdir):
    res = invoke("--json", "doctor")
    assert json.loads(res.output)["ok"] is True
    res = invoke("--json", "run", ok=False)
    assert res.exit_code == 2 and "evalforge init" in json.loads(res.output)["error"]


def test_no_secrets_in_cli_output(workdir, monkeypatch):
    monkeypatch.setenv("SECRET_KEY_ENV", "sk-livekey-abcdefghijklmnop1234")
    invoke("init", "--project", "demo")
    cfg = workdir / "evalforge.yaml"
    cfg.write_text(cfg.read_text() + "\n# provider using env var\n")
    text = cfg.read_text().replace(
        "providers:\n",
        "providers:\n  - name: real\n    type: openai\n"
        "    api_key_env: SECRET_KEY_ENV\n    base_url: http://127.0.0.1:9\n",
        1,
    )
    cfg.write_text(text)
    res = invoke("doctor")
    assert "SECRET_KEY_ENV is set" in res.output and "sk-livekey" not in res.output
