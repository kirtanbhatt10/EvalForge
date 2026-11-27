import time

import pytest
from fastapi.testclient import TestClient

from evalforge.config import Settings
from evalforge.server.app import create_app
from evalforge.storage.db import Database

ADMIN = "admin-test-key-0123456789abcdef"
H = {"Authorization": f"Bearer {ADMIN}"}

GOOD = [{"match": "france", "response": "Paris"}, {"match": "2 \\+ 2", "response": "4"}]
BAD = [{"match": "france", "response": "Lyon"}, {"match": "2 \\+ 2", "response": "4"}]
CASES = [
    {"id": "geo", "input": {"prompt": "Capital of France?"}, "expected_output": "Paris"},
    {"id": "math", "input": {"prompt": "What is 2 + 2?"}, "expected_output": "4", "tags": ["math"]},
]


def make_client(tmp_path, **overrides):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path / 'api.db'}",
        admin_api_key=ADMIN,
        json_logs=False,
        log_level="WARNING",
        **overrides,
    )
    db = Database(settings.database_url)
    db.create_all()
    return TestClient(create_app(settings, database=db))


@pytest.fixture
def client(tmp_path):
    with make_client(tmp_path) as c:
        yield c


def wait(client, path, statuses=("completed", "failed", "cancelled"), timeout=20):
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = client.get(path, headers=H).json()
        if data["status"] in statuses:
            return data
        time.sleep(0.05)
    raise AssertionError(f"timeout waiting for {path}: {data}")


def setup_project(client):
    p = client.post(
        "/api/v1/projects", json={"name": "API Demo", "slug": "api-demo"}, headers=H
    ).json()
    pid = p["id"]
    for name, rules in (("good", GOOD), ("bad", BAD)):
        r = client.put(
            f"/api/v1/projects/{pid}/providers/{name}",
            json={"name": name, "type": "mock", "options": {"rules": rules}},
            headers=H,
        )
        assert r.status_code == 200, r.text
        r = client.put(
            f"/api/v1/projects/{pid}/models/{name}",
            json={"name": name, "provider": name, "model": f"mock-{name}"},
            headers=H,
        )
        assert r.status_code == 200, r.text
    r = client.post(
        "/api/v1/datasets", json={"project_id": pid, "name": "qa", "cases": CASES}, headers=H
    )
    assert r.status_code == 201, r.text
    return pid, r.json()["id"]


def run(client, pid, model):
    r = client.post(
        "/api/v1/evaluations/run",
        headers=H,
        json={
            "project_id": pid,
            "dataset": "qa",
            "model": model,
            "evaluators": [{"type": "exact_match"}],
        },
    )
    assert r.status_code == 202, r.text
    return wait(client, f"/api/v1/experiments/{r.json()['id']}")


def test_health_headers_and_openapi(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    paths = client.get("/api/openapi.json").json()["paths"]
    for p in (
        "/api/v1/projects",
        "/api/v1/evaluations/run",
        "/api/v1/compare",
        "/api/v1/security/scans",
        "/api/v1/traces",
        "/api/v1/regressions",
    ):
        assert p in paths


def test_authentication_required(client):
    assert client.get("/api/v1/projects").status_code == 401
    r = client.get("/api/v1/projects", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401 and r.json()["error"]["type"] == "unauthenticated"
    assert client.get("/api/v1/projects", headers={"X-API-Key": ADMIN}).status_code == 200


def test_end_to_end_flow(client):
    pid, ds_id = setup_project(client)
    base = run(client, pid, "good")
    assert base["status"] == "completed" and base["summary"]["pass_rate"] == 1.0
    assert base["progress"] == 1.0
    cand = run(client, pid, "bad")
    results = client.get(f"/api/v1/experiments/{cand['id']}/results?status=fail", headers=H).json()
    assert results["total"] == 1 and results["items"][0]["output"] == "Lyon"

    cmp_ = client.post(
        "/api/v1/compare",
        headers=H,
        json={
            "project_id": pid,
            "baseline": base["id"],
            "candidate": cand["id"],
            "quality_gates": {"minimum_pass_rate": 0.9},
        },
    ).json()
    assert cmp_["regression"]["regressed"] and cmp_["gates"]["passed"] is False
    assert cmp_["regression"]["new_failures"][0]["baseline_output"] == "Paris"

    saved = client.post(
        "/api/v1/regressions",
        headers=H,
        json={
            "project_id": pid,
            "experiment_id": cand["id"],
            "suite": "core",
            "baseline_experiment_id": base["id"],
        },
    ).json()
    assert [c["case_id"] for c in saved] == ["geo"]
    reg = client.post(
        "/api/v1/regressions/run",
        headers=H,
        json={
            "project_id": pid,
            "suite": "core",
            "model": "bad",
            "evaluators": [{"type": "exact_match"}],
        },
    ).json()
    reg = wait(client, f"/api/v1/experiments/{reg['id']}")
    assert reg["summary"]["failed"] == 1

    md = client.get(f"/api/v1/experiments/{cand['id']}/export?format=markdown", headers=H)
    assert md.status_code == 200 and "EvalForge report" in md.text

    reviewed = client.post(
        f"/api/v1/experiments/{cand['id']}/results/geo/review",
        headers=H,
        json={"status": "pass", "note": "Lyon acceptable for this test"},
    )
    assert reviewed.json()["status"] == "pass"

    page = client.get(f"/api/v1/datasets/{ds_id}/cases?search=france", headers=H).json()
    assert page["total"] == 1
    exported = client.get(f"/api/v1/datasets/{ds_id}/export", headers=H)
    assert exported.text.count("\n") == 2

    overview = client.get("/api/v1/overview", headers=H).json()
    assert overview["total_experiments"] == 3 and overview["regression_cases"] == 1
    costs = client.get("/api/v1/analytics/costs", headers=H).json()
    assert costs["cost_is_estimate"] and len(costs["by_model"]) == 2


def test_arena_side_by_side(client):
    pid, _ = setup_project(client)
    r = client.post(
        "/api/v1/arena/run",
        headers=H,
        json={
            "project_id": pid,
            "dataset": "qa",
            "models": ["good", "bad"],
            "evaluators": [{"type": "exact_match"}],
        },
    ).json()
    for exp_id in r["experiments"]:
        wait(client, f"/api/v1/experiments/{exp_id}")
    cases = client.get(f"/api/v1/arena/{r['group_id']}/cases?project_id={pid}", headers=H).json()
    geo = next(c for c in cases["cases"] if c["case_id"] == "geo")
    assert geo["results"]["good"]["output"] == "Paris" and geo["results"]["bad"]["output"] == "Lyon"


def test_security_scan_needs_authorization(client):
    pid, _ = setup_project(client)
    body = {"project_id": pid, "model": "good", "suites": ["prompt_injection"]}
    r = client.post("/api/v1/security/scans", headers=H, json=body)
    assert r.status_code == 403
    r = client.post("/api/v1/security/scans", headers=H, json={**body, "authorized": True})
    assert r.status_code == 202 and "not proof" in r.json()["disclaimer"]
    scan = wait(client, f"/api/v1/security/scans/{r.json()['id']}")
    assert scan["summary"]["total"] == 4
    findings = client.get(f"/api/v1/security/findings?scan_id={scan['id']}", headers=H).json()
    assert len(findings) == 4 and all("remediation" in f for f in findings)


def test_traces_api(client):
    pid, _ = setup_project(client)
    trace = {
        "name": "agent",
        "spans": [
            {"span_id": "a", "name": "plan", "kind": "agent"},
            {
                "span_id": "b",
                "parent_span_id": "a",
                "name": "refund",
                "kind": "tool",
                "tool_name": "issue_refund",
                "tool_args": {"amount": 5},
            },
        ],
    }
    r = client.post("/api/v1/traces", headers=H, json={"project_id": pid, "trace": trace})
    assert r.status_code == 201
    tid = r.json()["id"]
    detail = client.get(f"/api/v1/traces/{tid}", headers=H).json()
    assert detail["analysis"]["tool_calls"] == 1
    analysis = client.post(
        f"/api/v1/traces/{tid}/analyze",
        headers=H,
        json={"policy": {"approval_required": ["issue_refund"]}},
    ).json()
    assert analysis["issues"][0]["type"] == "approval_bypass"


def test_project_scoped_keys_and_isolation(client):
    pid, _ = setup_project(client)
    other = client.post("/api/v1/projects", json={"name": "Other"}, headers=H).json()
    key = client.post(
        "/api/v1/api-keys", headers=H, json={"name": "scoped", "scopes": [f"project:{pid}"]}
    ).json()["key"]
    sh = {"Authorization": f"Bearer {key}"}
    assert [p["id"] for p in client.get("/api/v1/projects", headers=sh).json()] == [pid]
    assert client.get(f"/api/v1/projects/{other['id']}", headers=sh).status_code == 404
    assert client.post("/api/v1/projects", headers=sh, json={"name": "x"}).status_code == 403
    assert client.get("/api/v1/api-keys", headers=sh).status_code == 403
    exp = run(client, pid, "good")
    assert client.get(f"/api/v1/experiments/{exp['id']}", headers=sh).status_code == 200
    other_key = client.post(
        "/api/v1/api-keys", headers=H, json={"name": "other", "scopes": [f"project:{other['id']}"]}
    ).json()["key"]
    r = client.get(
        f"/api/v1/experiments/{exp['id']}", headers={"Authorization": f"Bearer {other_key}"}
    )
    assert r.status_code == 404
    assert (
        client.get("/api/v1/experiments", headers={"Authorization": f"Bearer {other_key}"}).json()[
            "total"
        ]
        == 0
    )


def test_provider_secrets_never_returned(client, monkeypatch):
    monkeypatch.setenv("OPENAI_TEST_KEY", "sk-proj-thisisaverysecretvalue123456")
    pid, _ = setup_project(client)
    client.put(
        f"/api/v1/projects/{pid}/providers/oa",
        headers=H,
        json={"name": "oa", "type": "openai", "api_key_env": "OPENAI_TEST_KEY"},
    )
    body = client.get(f"/api/v1/projects/{pid}", headers=H).text
    assert "thisisaverysecret" not in body and '"api_key_configured":true' in body
    r = client.put(
        f"/api/v1/projects/{pid}/providers/oa2",
        headers=H,
        json={
            "name": "oa2",
            "type": "openai",
            "api_key_env": "sk-proj-thisisaverysecretvalue123456",
        },
    )
    assert r.status_code == 422 and "thisisaverysecret" not in r.text


def test_custom_code_evaluators_rejected_over_api(client):
    pid, _ = setup_project(client)
    r = client.post(
        "/api/v1/evaluations/run",
        headers=H,
        json={
            "project_id": pid,
            "dataset": "qa",
            "model": "good",
            "evaluators": [{"type": "custom", "target": "/etc/passwd.py:x"}],
        },
    )
    assert r.status_code == 400 and "disabled" in r.json()["error"]["message"]


def test_invalid_dataset_import_has_helpful_errors(client):
    pid, ds_id = setup_project(client)
    r = client.post(
        f"/api/v1/datasets/{ds_id}/import",
        headers=H,
        json={"format": "jsonl", "content": '{"id": "x", "input": {}}\n{oops\n'},
    )
    assert r.status_code == 422
    assert any("line 2" in d for d in r.json()["error"]["details"])
    r = client.post(
        "/api/v1/datasets", headers=H, json={"project_id": pid, "name": "x", "cases": [{"id": "a"}]}
    )
    assert r.status_code == 422


def test_rate_limit_and_body_size(tmp_path):
    with make_client(tmp_path, rate_limit_per_minute=5, max_request_bytes=1000) as c:
        codes = [c.get("/api/v1/projects", headers=H).status_code for _ in range(8)]
        assert codes[:5] == [200] * 5 and 429 in codes[5:]
    with make_client(tmp_path, max_request_bytes=1000) as c:
        r = c.post("/api/v1/projects", headers=H, json={"name": "x" * 5000})
        assert r.status_code == 413


def test_errors_are_sanitized(client):
    r = client.get("/api/v1/experiments/does-not-exist", headers=H)
    assert r.status_code == 404 and set(r.json()) == {"error"}
    assert "Traceback" not in r.text


def test_remote_sdk_against_server(client):
    from evalforge.metrics import ExactMatch
    from evalforge.sdk.remote import RemoteEvalForge
    from evalforge.tracing.recorder import Tracer

    pid, _ = setup_project(client)
    forge = RemoteEvalForge(
        "api-demo", api_key=ADMIN, base_url="http://testserver", transport=client._transport
    )
    assert forge.project_id == pid
    forge.create_dataset("remote-ds", CASES)
    exp = forge.evaluate("remote-ds", "good", [ExactMatch()], poll_s=0.05)
    assert exp.summary().pass_rate == 1.0
    assert len(exp.results()) == 2
    tracer = Tracer(sink=forge.record_trace)
    with tracer.trace("remote-agent") as t, t.tool("search"):
        pass
    assert client.get("/api/v1/traces", headers=H).json()["total"] == 1


def test_demo_seed_only_in_demo_mode(tmp_path):
    with make_client(tmp_path) as c:
        assert c.post("/api/v1/demo/seed", headers=H).status_code == 403
    with make_client(tmp_path, demo_mode=True) as c:
        assert c.post("/api/v1/demo/seed", headers=H).status_code == 202
        deadline = time.time() + 60
        while time.time() < deadline:
            projects = c.get("/api/v1/projects", headers=H).json()
            demo = next((p for p in projects if p["slug"] == "evalforge-demo"), None)
            if (
                demo
                and c.get(f"/api/v1/traces?project_id={demo['id']}", headers=H).json()["total"] == 4
            ):
                break
            time.sleep(0.2)
        assert demo and demo["environment"] == "demo"


def test_provider_options_redacted(tmp_path):
    with make_client(tmp_path) as c:
        pid, _ = setup_project(c)
        c.put(
            f"/api/v1/projects/{pid}/providers/h",
            headers=H,
            json={
                "name": "h",
                "type": "http",
                "options": {
                    "url": "http://x",
                    "headers": {"Authorization": "Bearer sk-abcdefghijklmnop12345"},
                },
            },
        )
        assert "sk-abcdefghijklmnop12345" not in c.get(f"/api/v1/projects/{pid}", headers=H).text


async def test_job_queue_is_bounded():
    import asyncio

    from evalforge.server.jobs import JobManager, JobQueueFull

    jobs = JobManager(max_concurrent=1, max_pending=2)
    gate = asyncio.Event()
    jobs.submit("a", gate.wait)
    jobs.submit("b", gate.wait)
    with pytest.raises(JobQueueFull):
        jobs.submit("c", gate.wait)
    gate.set()
    await jobs.wait("a", timeout=2)
    await jobs.wait("b", timeout=2)
    await asyncio.sleep(0)
    jobs.submit("d", gate.wait)  # capacity is released once jobs finish
    await jobs.shutdown()
