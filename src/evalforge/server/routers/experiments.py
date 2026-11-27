"""Experiments, evaluation runs, Model Arena and comparisons."""

from __future__ import annotations

import uuid
from typing import Any, cast

from fastapi import APIRouter, Query
from fastapi.responses import PlainTextResponse

from evalforge.core.models import ExperimentSummary, RunSettings
from evalforge.errors import NotFoundError
from evalforge.regression.gates import evaluate_gates
from evalforge.server.deps import AppContext, Ctx, CurrentPrincipal, load_project
from evalforge.server.schemas import ArenaRun, CompareRequest, EvaluationRun, Page, ReviewRequest
from evalforge.services.datasets import DatasetService
from evalforge.services.experiments import ExperimentService
from evalforge.services.projects import ProjectService
from evalforge.services.reports import Format, comparison_markdown, experiment_markdown, render
from evalforge.services.security import SecurityService

router = APIRouter(tags=["experiments"])


def _svc(ctx: AppContext) -> ExperimentService:
    return ExperimentService(ctx.db)


def _clamp(ctx: AppContext, settings: RunSettings | None) -> RunSettings:
    s = settings or RunSettings(
        concurrency=ctx.settings.default_concurrency,
        timeout_s=ctx.settings.default_timeout_s,
        store_raw_io=ctx.settings.store_raw_io,
    )
    return s.model_copy(
        update={
            "concurrency": min(s.concurrency, ctx.settings.max_concurrency),
            "store_raw_io": s.store_raw_io and ctx.settings.store_raw_io,
        }
    )


def _check_exp(ctx: AppContext, principal: CurrentPrincipal, experiment_id: str) -> dict[str, Any]:
    exp = _svc(ctx).get(experiment_id)
    if not principal.can_access(exp["project_id"]):
        raise NotFoundError(f"experiment '{experiment_id}' not found")
    return exp


def _schedule(ctx: AppContext, exp_id: str, gates: Any = None) -> None:
    svc = _svc(ctx)

    async def job() -> None:
        summary = await svc.execute(exp_id)
        if gates is not None:
            svc.record_gate(exp_id, evaluate_gates(gates, summary))

    ctx.jobs.submit(exp_id, job)


@router.post("/evaluations/run", status_code=202)
def run_evaluation(body: EvaluationRun, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    project = load_project(ctx, principal, body.project_id)
    svc = _svc(ctx)
    # Custom-code evaluators are never accepted over the API (allow_custom_code=False).
    exp_id = svc.prepare(
        project.id,
        body.dataset,
        body.model,
        list(body.evaluators),
        dataset_version=body.dataset_version,
        settings=_clamp(ctx, body.settings),
        judge_model=body.judge_model,
        name=body.name,
        case_ids=body.case_ids,
    )
    _schedule(ctx, exp_id, body.quality_gates)
    ctx.access.audit(principal.name, "experiment.run", project_id=project.id, target=exp_id)
    return svc.get(exp_id)


@router.post("/arena/run", status_code=202)
def run_arena(body: ArenaRun, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    project = load_project(ctx, principal, body.project_id)
    with ctx.db.session() as s:
        ds = DatasetService(s).get(ProjectService(s).get(project.id), body.dataset)
        pinned = ds.latest_version  # identical inputs for every contender
    group = uuid.uuid4().hex
    svc = _svc(ctx)
    ids = []
    for model in body.models:
        exp_id = svc.prepare(
            project.id,
            body.dataset,
            model,
            list(body.evaluators),
            dataset_version=pinned,
            settings=_clamp(ctx, body.settings),
            judge_model=body.judge_model,
            group_id=group,
            name=f"arena: {model} on {body.dataset} v{pinned}",
        )
        _schedule(ctx, exp_id)
        ids.append(exp_id)
    ctx.access.audit(principal.name, "arena.run", project_id=project.id, target=group)
    return {"group_id": group, "dataset_version": pinned, "experiments": ids}


@router.get("/arena/{group_id}")
def arena_group(
    group_id: str, ctx: Ctx, principal: CurrentPrincipal, project_id: str = Query(...)
) -> dict[str, Any]:
    project = load_project(ctx, principal, project_id)
    items, _ = _svc(ctx).list(project.id, limit=50)
    members = [e for e in items if e["group_id"] == group_id]
    if not members:
        raise NotFoundError("arena group not found")
    return {"group_id": group_id, "experiments": members}


@router.get("/arena/{group_id}/cases")
def arena_cases(
    group_id: str,
    ctx: Ctx,
    principal: CurrentPrincipal,
    project_id: str = Query(...),
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
) -> dict[str, Any]:
    """Side-by-side outputs per case for every model in an arena group."""
    group = arena_group(group_id, ctx, principal, project_id)["experiments"]
    svc = _svc(ctx)
    per_model: dict[str, dict[str, Any]] = {}
    case_ids: list[str] = []
    total = 0
    for exp in group:
        rows, total = svc.results(exp["id"], offset=offset, limit=limit)
        per_model[exp["model_name"]] = {r.case_id: r.model_dump(mode="json") for r in rows}
        for r in rows:
            if r.case_id not in case_ids:
                case_ids.append(r.case_id)
    return {
        "models": [e["model_name"] for e in group],
        "total": total,
        "offset": offset,
        "cases": [
            {"case_id": cid, "results": {m: per_model[m].get(cid) for m in per_model}}
            for cid in case_ids
        ],
    }


@router.get("/experiments")
def list_experiments(
    ctx: Ctx,
    principal: CurrentPrincipal,
    project_id: str | None = None,
    status: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> Page:
    pid = load_project(ctx, principal, project_id).id if project_id else None
    items, total = _svc(ctx).list(
        pid, project_ids=principal.project_ids(), status=status, offset=offset, limit=limit
    )
    return Page(items=items, total=total, offset=offset, limit=limit)


@router.get("/experiments/{experiment_id}")
def get_experiment(experiment_id: str, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    return _check_exp(ctx, principal, experiment_id)


@router.delete("/experiments/{experiment_id}", status_code=204)
def delete_experiment(experiment_id: str, ctx: Ctx, principal: CurrentPrincipal) -> None:
    exp = _check_exp(ctx, principal, experiment_id)
    _svc(ctx).delete(experiment_id)
    ctx.access.audit(
        principal.name, "experiment.delete", project_id=exp["project_id"], target=experiment_id
    )


@router.get("/experiments/{experiment_id}/results")
def experiment_results(
    experiment_id: str,
    ctx: Ctx,
    principal: CurrentPrincipal,
    status: str | None = None,
    search: str | None = Query(None, max_length=200),
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> Page:
    _check_exp(ctx, principal, experiment_id)
    rows, total = _svc(ctx).results(
        experiment_id, offset=offset, limit=limit, status=status, search=search
    )
    return Page(
        items=[r.model_dump(mode="json") for r in rows], total=total, offset=offset, limit=limit
    )


@router.post("/experiments/{experiment_id}/cancel")
def cancel(experiment_id: str, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, str]:
    _check_exp(ctx, principal, experiment_id)
    return {"status": _svc(ctx).cancel(experiment_id)}


@router.post("/experiments/{experiment_id}/retry-failed", status_code=202)
def retry_failed(experiment_id: str, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    _check_exp(ctx, principal, experiment_id)
    svc = _svc(ctx)
    ctx.jobs.submit(f"{experiment_id}-retry", lambda: svc.retry_failed(experiment_id))
    return {"status": "retrying", "experiment_id": experiment_id}


@router.post("/experiments/{experiment_id}/reproduce", status_code=202)
def reproduce(experiment_id: str, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    exp = _check_exp(ctx, principal, experiment_id)
    new_id = _svc(ctx).reproduce(experiment_id)
    _schedule(ctx, new_id)
    ctx.access.audit(
        principal.name, "experiment.reproduce", project_id=exp["project_id"], target=new_id
    )
    return _svc(ctx).get(new_id)


@router.post("/experiments/{experiment_id}/results/{case_id}/review")
def review(
    experiment_id: str, case_id: str, body: ReviewRequest, ctx: Ctx, principal: CurrentPrincipal
) -> dict[str, Any]:
    exp = _check_exp(ctx, principal, experiment_id)
    result = _svc(ctx).review(
        experiment_id, case_id, status=body.status, note=body.note, reviewer=principal.name
    )
    ctx.access.audit(
        principal.name,
        "result.review",
        project_id=exp["project_id"],
        target=f"{experiment_id}/{case_id}",
        details={"status": body.status},
    )
    return result.model_dump(mode="json")


@router.get("/experiments/{experiment_id}/export", response_class=PlainTextResponse)
def export_experiment(
    experiment_id: str,
    ctx: Ctx,
    principal: CurrentPrincipal,
    format: str = Query("markdown", pattern="^(json|markdown|html)$"),
) -> PlainTextResponse:
    exp = _check_exp(ctx, principal, experiment_id)
    failures = [
        r.model_dump(mode="json")
        for r in _svc(ctx).results(experiment_id, status="fail", limit=200)[0]
    ]
    body = render(
        {**exp, "failures": failures},
        experiment_markdown(exp, failures),
        format,  # type: ignore[arg-type]
        exp["name"],
    )
    media = {"json": "application/json", "markdown": "text/markdown", "html": "text/html"}[format]
    ext = {"json": "json", "markdown": "md", "html": "html"}[format]
    return PlainTextResponse(
        body,
        media_type=media,
        headers={
            "content-disposition": f'attachment; filename="evalforge-{experiment_id[:12]}.{ext}"'
        },
    )


@router.post("/compare")
def compare(body: CompareRequest, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    project = load_project(ctx, principal, body.project_id)
    svc = _svc(ctx)
    cand = svc.resolve_ref(project.id, body.candidate)
    base = svc.resolve_ref(project.id, body.baseline, exclude=cand)
    report = svc.compare(base, cand, body.thresholds)
    out: dict[str, Any] = {"regression": report.model_dump(mode="json")}
    if body.quality_gates is not None:
        summary = ExperimentSummary.model_validate(svc.get(cand)["summary"])
        out["gates"] = evaluate_gates(body.quality_gates, summary, regression=report).model_dump(
            mode="json"
        )
    return out


@router.post("/regressions/compare")
def regressions_compare(
    body: CompareRequest, ctx: Ctx, principal: CurrentPrincipal
) -> dict[str, Any]:
    return compare(body, ctx, principal)


@router.post("/compare/export", response_class=PlainTextResponse)
def compare_export(
    body: CompareRequest,
    ctx: Ctx,
    principal: CurrentPrincipal,
    format: str = Query("markdown", pattern="^(json|markdown|html)$"),
) -> PlainTextResponse:
    project = load_project(ctx, principal, body.project_id)
    svc = _svc(ctx)
    cand = svc.resolve_ref(project.id, body.candidate)
    report = svc.compare(
        svc.resolve_ref(project.id, body.baseline, exclude=cand), cand, body.thresholds
    )
    return PlainTextResponse(
        render(
            report.model_dump(mode="json"),
            comparison_markdown(report),
            cast(Format, format),
            "EvalForge regression report",
        )
    )


@router.get("/reports")
def reports_index(
    ctx: Ctx, principal: CurrentPrincipal, project_id: str = Query(...)
) -> dict[str, Any]:
    """Recent artefacts that can be exported as reports."""
    project = load_project(ctx, principal, project_id)
    experiments, _ = _svc(ctx).list(project.id, status="completed", limit=20)
    scans, _ = SecurityService(ctx.db).list(project.id, limit=20)
    return {
        "experiments": [
            {"id": e["id"], "name": e["name"], "export": f"/api/v1/experiments/{e['id']}/export"}
            for e in experiments
        ],
        "security_scans": [
            {
                "id": s["id"],
                "model_name": s["model_name"],
                "findings": f"/api/v1/security/findings?scan_id={s['id']}",
            }
            for s in scans
        ],
    }
