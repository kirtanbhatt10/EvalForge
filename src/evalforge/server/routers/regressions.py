from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from evalforge.errors import NotFoundError
from evalforge.server.deps import Ctx, CurrentPrincipal, load_project
from evalforge.server.schemas import RegressionRun, RegressionSave
from evalforge.services.experiments import ExperimentService
from evalforge.services.regressions import RegressionService

router = APIRouter(prefix="/regressions", tags=["regressions"])


@router.get("")
def list_cases(
    ctx: Ctx, principal: CurrentPrincipal, project_id: str = Query(...), suite: str | None = None
) -> dict[str, Any]:
    project = load_project(ctx, principal, project_id)
    svc = RegressionService(ctx.db)
    return {"suites": svc.suites(project.id), "cases": svc.list(project.id, suite)}


@router.post("", status_code=201)
def save(body: RegressionSave, ctx: Ctx, principal: CurrentPrincipal) -> list[dict[str, Any]]:
    project = load_project(ctx, principal, body.project_id)
    exp = ExperimentService(ctx.db).get(body.experiment_id)
    if exp["project_id"] != project.id:
        raise NotFoundError("experiment not found in this project")
    saved = RegressionService(ctx.db).save_from_experiment(
        body.experiment_id,
        case_ids=body.case_ids,
        suite=body.suite,
        baseline_experiment_id=body.baseline_experiment_id,
        reason=body.reason,
    )
    ctx.access.audit(
        principal.name,
        "regression.save",
        project_id=project.id,
        target=body.suite,
        details={"cases": [c["case_id"] for c in saved]},
    )
    return saved


@router.post("/run", status_code=202)
def run_suite(body: RegressionRun, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    project = load_project(ctx, principal, body.project_id)
    dataset = RegressionService(ctx.db).dataset_for_suite(project.id, body.suite)
    svc = ExperimentService(ctx.db)
    exp_id = svc.prepare(
        project.id,
        dataset,
        body.model,
        list(body.evaluators),
        kind="regression",
        name=f"regression suite '{body.suite}' on {body.model}",
    )
    ctx.jobs.submit(exp_id, lambda: svc.execute(exp_id))
    return svc.get(exp_id)


@router.delete("/{suite}/{case_id}", status_code=204)
def delete_case(
    suite: str, case_id: str, ctx: Ctx, principal: CurrentPrincipal, project_id: str = Query(...)
) -> None:
    project = load_project(ctx, principal, project_id)
    RegressionService(ctx.db).delete_case(project.id, suite, case_id)
