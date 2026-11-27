import pytest

from evalforge.core.models import ModelConfig, ProviderSpec, TestCase
from evalforge.errors import ConflictError, NotFoundError
from evalforge.services.access import AccessService
from evalforge.services.analytics import AnalyticsService
from evalforge.services.datasets import DatasetService
from evalforge.services.experiments import ExperimentService
from evalforge.services.projects import ProjectService, provider_dict
from evalforge.services.regressions import RegressionService
from evalforge.services.reports import comparison_markdown, experiment_markdown
from evalforge.services.security import SecurityService
from evalforge.services.traces import TraceService
from evalforge.tracing.recorder import Tracer

EVALS = [{"type": "exact_match"}, {"type": "not_empty"}]


def test_project_crud_and_provider_secret_hygiene(db, monkeypatch):
    monkeypatch.setenv("MY_KEY", "sk-supersecretvalue1234567890")
    with db.session() as s:
        ps = ProjectService(s)
        p = ps.create("Another one")
        assert p.slug == "another-one"
        with pytest.raises(ConflictError):
            ps.create("Another one")
        row = ps.upsert_provider(p, ProviderSpec(name="oa", type="openai", api_key_env="MY_KEY"))
        d = provider_dict(row)
        assert d["api_key_configured"] is True
        assert "sk-supersecret" not in str(d)
        with pytest.raises(NotFoundError):
            ps.upsert_model(p, ModelConfig(name="x", provider="missing", model="m"))


def test_dataset_versioning_paging_and_duplication(db, project):
    with db.session() as s:
        p = ProjectService(s).get(project)
        dss = DatasetService(s)
        ds = dss.get(p, "qa")
        assert ds.latest_version == 1
        same = dss.add_version(
            ds, [TestCase.model_validate(c.model_dump()) for c in dss.iter_cases(dss.version(ds))]
        )
        assert same.version == 1  # identical content -> no new version
        dss.add_version(ds, [TestCase(id="only", input={"prompt": "x"})], note="trim")
        assert ds.latest_version == 2 and dss.version(ds, 1).case_count == 4
        page, total = dss.page_cases(dss.version(ds, 1), search="france")
        assert total == 1 and page[0].id == "geo"
        _, tagged = dss.page_cases(dss.version(ds, 1), tag="support")
        assert tagged == 1
        dup = dss.duplicate(p, "qa", "qa-copy")
        assert dup.latest_version == 1 and dss.version(dup).case_count == 1


async def test_full_experiment_lifecycle(db, project):
    svc = ExperimentService(db)
    base_id = svc.prepare(project, "qa", "v1", EVALS)
    progress = []
    summary = await svc.execute(base_id, on_progress=lambda d, t: progress.append(d))
    assert summary.total_cases == 4 and summary.passed == 4
    exp = svc.get(base_id)
    assert exp["status"] == "completed" and exp["completed_cases"] == 4
    rec = exp["reproducibility"]
    assert rec["dataset_hash"] and rec["model_config_snapshot"]["model"] == "mock-good"
    assert rec["reproducibility"] == "exact" and rec["evaluators"][0]["type"] == "exact_match"

    cand_id = svc.prepare(project, "qa", "v2", EVALS)
    await svc.execute(cand_id)
    results, total = svc.results(cand_id, status="fail")
    assert total == 2 and {r.case_id for r in results} == {"geo", "refund"}

    rep = svc.compare(base_id, cand_id)
    assert rep.regressed and {c.case_id for c in rep.new_failures} == {"geo", "refund"}
    assert rep.severity.value == "critical"  # 'refund' is tagged security
    assert "Lyon" in comparison_markdown(rep)
    assert "Pass rate" in experiment_markdown(svc.get(cand_id), [r.model_dump() for r in results])

    # failures become permanent regression tests
    regs = RegressionService(db)
    saved = regs.save_from_experiment(cand_id, baseline_experiment_id=base_id, suite="core")
    assert {c["case_id"] for c in saved} == {"geo", "refund"}
    assert saved[0]["baseline_output"] and saved[0]["failing_output"]
    ds_name = regs.dataset_for_suite(project, "core")
    reg_id = svc.prepare(project, ds_name, "v2", EVALS, kind="regression")
    reg_summary = await svc.execute(reg_id)
    assert reg_summary.total_cases == 2 and reg_summary.failed == 2  # suite catches them
    fixed_id = svc.prepare(project, ds_name, "v1", EVALS, kind="regression")
    assert (await svc.execute(fixed_id)).passed == 2


async def test_retry_reproduce_review_cancel(db, project):
    with db.session() as s:
        ps = ProjectService(s)
        p = ps.get(project)
        ps.upsert_provider(
            p,
            ProviderSpec(
                name="flaky", type="mock", options={"behavior": "echo", "fail_on": "France"}
            ),
        )
        ps.upsert_model(p, ModelConfig(name="flaky", provider="flaky", model="m"))
    svc = ExperimentService(db)
    exp_id = svc.prepare(project, "qa", "flaky", [{"type": "not_empty"}])
    s1 = await svc.execute(exp_id)
    assert s1.errored == 1
    with db.session() as s:  # fix the provider then retry only the failed case
        ps = ProjectService(s)
        ps.upsert_provider(
            ps.get(project), ProviderSpec(name="flaky", type="mock", options={"behavior": "echo"})
        )
    s2 = await svc.retry_failed(exp_id)
    assert s2.errored == 0 and s2.total_cases == 4

    repro = svc.reproduce(exp_id)
    assert (await svc.execute(repro)).total_cases == 4
    assert svc.get(repro)["reproducibility"]["reproduced_from"] == exp_id

    reviewed = svc.review(exp_id, "geo", status="fail", note="tone is wrong", reviewer="kirtan")
    assert reviewed.status.value == "fail"
    assert reviewed.metric("human_review").kind.value == "human"
    assert svc.get(exp_id)["summary"]["failed"] == 1

    queued = svc.prepare(project, "qa", "v1", EVALS)
    assert svc.cancel(queued) == "cancelled"
    with pytest.raises(ConflictError):
        await svc.execute(queued)


async def test_cross_project_isolation(db, project):
    with db.session() as s:
        ps = ProjectService(s)
        other = ps.create("Other", slug="other")
        ps.upsert_provider(other, ProviderSpec(name="good", type="mock"))
        ps.upsert_model(other, ModelConfig(name="v1", provider="good", model="m"))
        DatasetService(s).create(other, "qa", [TestCase(id="x", input={"prompt": "x"})])
        other_id = other.id
        demo_id = ps.get(project).id
    svc = ExperimentService(db)
    a = svc.prepare(project, "qa", "v1", EVALS)
    b = svc.prepare("other", "qa", "v1", EVALS)
    await svc.execute(a)
    await svc.execute(b)
    with pytest.raises(ConflictError, match="different projects"):
        svc.compare(a, b)
    with pytest.raises(NotFoundError):
        svc.get(a, project_id=other_id)
    items, _ = svc.list(project_ids=[demo_id])
    assert {i["id"] for i in items} == {a}
    with db.session() as s, pytest.raises(NotFoundError):
        DatasetService(s).get(ProjectService(s).get("other"), "does-not-exist")
    assert other_id != demo_id


async def test_security_service_and_traces(db, project):
    sec = SecurityService(db)
    scan_id = sec.prepare(
        project, "vulnerable", ["prompt_injection", "tool_security"], authorized_by="tester"
    )
    summary = await sec.execute(scan_id)
    assert summary.failed > 0 and sec.get(scan_id)["status"] == "completed"
    crit = sec.findings(scan_id, result="fail", severity="critical")
    assert crit and all(f["evidence"] for f in crit)

    tracer = Tracer()
    with tracer.trace("agent", input={"q": "x", "api_key": "sk-abcdefghijklmnopqrstuvwxyz"}) as t:
        with t.tool("search", args={"q": "x"}):
            pass
    traces = TraceService(db)
    pk = traces.ingest(project, tracer.traces[0])
    _, stored = traces.get(pk)
    assert stored.input["api_key"] == "[REDACTED]"
    assert traces.analyze(pk)["tool_calls"] == 1
    items, total = traces.list()
    assert total == 1 and items[0]["tool_calls"] == 1


async def test_api_keys_audit_and_analytics(db, project):
    access = AccessService(db)
    token, meta = access.create_key("ci", ["project:abc"])
    assert token.startswith("efk_") and token not in str(access.list_keys())
    principal = access.verify(token)
    assert principal and principal.project_ids() == ["abc"] and not principal.is_admin
    assert access.verify("efk_wrong") is None
    access.revoke(meta["id"])
    assert access.verify(token) is None
    access.audit("tester", "project.update", details={"api_key": "sk-abcdefghijklmnopqrstu"})
    assert access.audit_events()[0]["details"]["api_key"] == "[REDACTED]"

    svc = ExperimentService(db)
    await svc.execute(svc.prepare(project, "qa", "v1", EVALS))
    an = AnalyticsService(db)
    series = an.experiment_series(None)
    assert len(series) == 1 and series[0]["provider"] == "mock"
    assert an.by_model(series)[0]["cases"] == 4
    ov = an.overview(None)
    assert ov["total_experiments"] == 1 and ov["passing_cases"] == 4 and ov["cost_is_estimate"]


async def test_retention_purge(db, project):
    svc = ExperimentService(db)
    exp = svc.prepare(project, "qa", "v1", EVALS)
    await svc.execute(exp)
    assert svc.purge_raw_io(older_than_days=0) == 4
    results, _ = svc.results(exp)
    assert all(r.output is None for r in results) and all(r.metrics for r in results)
