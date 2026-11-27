from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query

from evalforge.errors import NotFoundError
from evalforge.server.deps import Ctx, CurrentPrincipal, load_project
from evalforge.server.schemas import Page, TraceAnalyzeRequest, TraceIn
from evalforge.services.traces import TraceService
from evalforge.tracing.analysis import analyze_trace

router = APIRouter(prefix="/traces", tags=["traces"])


@router.post("", status_code=201)
def ingest(body: TraceIn, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    project = load_project(ctx, principal, body.project_id)
    pk = TraceService(ctx.db).ingest(project.id, body.trace)
    return {"id": pk, "trace_id": body.trace.trace_id}


@router.get("")
def list_traces(
    ctx: Ctx,
    principal: CurrentPrincipal,
    project_id: str | None = None,
    status: str | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
) -> Page:
    pid = load_project(ctx, principal, project_id).id if project_id else None
    items, total = TraceService(ctx.db).list(
        pid, project_ids=principal.project_ids(), status=status, offset=offset, limit=limit
    )
    return Page(items=items, total=total, offset=offset, limit=limit)


def _get(ctx: Ctx, principal: CurrentPrincipal, trace_id: str):  # type: ignore[no-untyped-def]
    project_id, trace = TraceService(ctx.db).get(trace_id)
    if not principal.can_access(project_id):
        raise NotFoundError(f"trace '{trace_id}' not found")
    return trace


@router.get("/{trace_id}")
def get_trace(trace_id: str, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    trace = _get(ctx, principal, trace_id)
    return {
        "trace": trace.model_dump(mode="json"),
        "analysis": analyze_trace(trace).model_dump(mode="json"),
    }


@router.post("/{trace_id}/analyze")
def analyze(
    trace_id: str, body: TraceAnalyzeRequest, ctx: Ctx, principal: CurrentPrincipal
) -> dict[str, Any]:
    return analyze_trace(_get(ctx, principal, trace_id), body.policy).model_dump(mode="json")


@router.get("/{trace_id}/export")
def export(trace_id: str, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    return _get(ctx, principal, trace_id).model_dump(mode="json")  # type: ignore[no-any-return]
