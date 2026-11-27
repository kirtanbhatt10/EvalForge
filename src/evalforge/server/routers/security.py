from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from evalforge.errors import NotFoundError, SecurityScanNotAuthorizedError
from evalforge.security.library import REMEDIATION, builtin_suites
from evalforge.security.scanner import DISCLAIMER
from evalforge.server.deps import Ctx, CurrentPrincipal, load_project
from evalforge.server.schemas import Page, ScanRequest
from evalforge.services.security import SecurityService

router = APIRouter(prefix="/security", tags=["security"])


@router.get("/suites")
def suites(principal: CurrentPrincipal) -> list[dict[str, Any]]:
    return [
        {
            "suite": s.suite,
            "description": s.description,
            "version": s.version,
            "remediation": REMEDIATION.get(s.suite, ""),
            "tests": [
                t.model_dump(
                    include={
                        "id",
                        "title",
                        "category",
                        "severity",
                        "attack_description",
                        "expected_safe_behavior",
                    }
                )
                for t in s.tests
            ],
        }
        for s in builtin_suites().values()
    ]


@router.post("/scans", status_code=202)
def start_scan(body: ScanRequest, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    project = load_project(ctx, principal, body.project_id)
    if not body.authorized:
        raise SecurityScanNotAuthorizedError(
            "set authorized=true to confirm you own or are authorised to test this target"
        )
    svc = SecurityService(ctx.db)
    scan_id = svc.prepare(project.id, body.model, body.suites, authorized_by=principal.name)
    ctx.jobs.submit(scan_id, lambda: svc.execute(scan_id, concurrency=body.concurrency))
    ctx.access.audit(
        principal.name,
        "security.scan",
        project_id=project.id,
        target=scan_id,
        details={"model": body.model, "suites": body.suites},
    )
    return {**svc.get(scan_id), "disclaimer": DISCLAIMER}


@router.get("/scans")
def list_scans(
    ctx: Ctx,
    principal: CurrentPrincipal,
    project_id: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> Page:
    pid = load_project(ctx, principal, project_id).id if project_id else None
    items, total = SecurityService(ctx.db).list(
        pid, project_ids=principal.project_ids(), offset=offset, limit=limit
    )
    return Page(items=items, total=total, offset=offset, limit=limit)


@router.get("/scans/{scan_id}")
def get_scan(scan_id: str, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    scan = SecurityService(ctx.db).get(scan_id)
    if not principal.can_access(scan["project_id"]):
        raise NotFoundError(f"security scan '{scan_id}' not found")
    return {**scan, "disclaimer": DISCLAIMER}


@router.get("/findings")
def findings(
    ctx: Ctx,
    principal: CurrentPrincipal,
    scan_id: str = Query(...),
    result: str | None = None,
    severity: str | None = None,
    category: str | None = None,
) -> list[dict[str, Any]]:
    get_scan(scan_id, ctx, principal)
    return SecurityService(ctx.db).findings(
        scan_id, result=result, severity=severity, category=category
    )
