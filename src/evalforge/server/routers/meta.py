"""Health, overview, analytics, settings metadata, API keys and audit log."""

from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Query

from evalforge.evaluators.judge import JUDGE_PROMPTS
from evalforge.evaluators.registry import available_evaluators
from evalforge.providers.registry import available_provider_types
from evalforge.server.deps import AdminPrincipal, Ctx, CurrentPrincipal, load_project
from evalforge.server.schemas import ApiKeyCreate
from evalforge.services.analytics import AnalyticsService
from evalforge.version import __version__

router = APIRouter(tags=["meta"])

ENV_HINTS = ["OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"]


@router.get("/health")
def health(ctx: Ctx) -> dict[str, Any]:
    with ctx.db.session() as s:
        s.execute(__import__("sqlalchemy").text("SELECT 1"))
    return {
        "status": "ok",
        "version": __version__,
        "auth_mode": ctx.settings.auth_mode,
        "demo_mode": ctx.settings.demo_mode,
        "running_jobs": len(ctx.jobs.running()),
    }


@router.get("/overview")
def overview(
    ctx: Ctx, principal: CurrentPrincipal, project_id: str | None = None
) -> dict[str, Any]:
    ids = [load_project(ctx, principal, project_id).id] if project_id else principal.project_ids()
    an = AnalyticsService(ctx.db)
    data = an.overview(ids)
    data["recent_experiments"] = an.experiment_series(ids, limit=10)[::-1]
    return data


@router.get("/analytics/costs")
def costs(
    ctx: Ctx,
    principal: CurrentPrincipal,
    project_id: str | None = None,
    limit: int = Query(100, ge=1, le=1000),
) -> dict[str, Any]:
    ids = [load_project(ctx, principal, project_id).id] if project_id else principal.project_ids()
    an = AnalyticsService(ctx.db)
    series = an.experiment_series(ids, limit=limit)
    return {
        "series": series,
        "by_model": an.by_model(series),
        "cost_is_estimate": True,
        "note": "Costs are estimates computed from the pricing you configure.",
    }


@router.get("/meta")
def meta(principal: CurrentPrincipal) -> dict[str, Any]:
    return {
        "version": __version__,
        "provider_types": available_provider_types(),
        "evaluators": available_evaluators(),
        "judge_prompts": {
            k: {"version": v.version, "requires": list(v.requires)}
            for k, v in JUDGE_PROMPTS.items()
        },
        # Only presence is reported, never values.
        "env_credentials": {name: bool(os.environ.get(name)) for name in ENV_HINTS},
    }


@router.get("/settings")
def settings_view(ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    s = ctx.settings
    url = s.resolved_database_url()
    return {
        "auth_mode": s.auth_mode,
        "database": "postgresql" if url.startswith("postgres") else "sqlite",
        "store_raw_io": s.store_raw_io,
        "retention_days": s.retention_days,
        "max_concurrency": s.max_concurrency,
        "rate_limit_per_minute": s.rate_limit_per_minute,
        "max_request_bytes": s.max_request_bytes,
        "security_max_requests_per_scan": s.security_max_requests_per_scan,
        "telemetry": "none",
    }


@router.get("/api-keys")
def list_keys(ctx: Ctx, principal: AdminPrincipal) -> list[dict[str, Any]]:
    return ctx.access.list_keys()


@router.post("/api-keys", status_code=201)
def create_key(body: ApiKeyCreate, ctx: Ctx, principal: AdminPrincipal) -> dict[str, Any]:
    token, meta_ = ctx.access.create_key(body.name, body.scopes)
    ctx.access.audit(
        principal.name, "apikey.create", target=body.name, details={"scopes": body.scopes}
    )
    return {**meta_, "key": token, "warning": "Store this key now; it will not be shown again."}


@router.delete("/api-keys/{key_id}", status_code=204)
def revoke_key(key_id: str, ctx: Ctx, principal: AdminPrincipal) -> None:
    ctx.access.revoke(key_id)
    ctx.access.audit(principal.name, "apikey.revoke", target=key_id)


@router.post("/demo/seed", status_code=202)
def seed_demo(ctx: Ctx, principal: AdminPrincipal) -> dict[str, Any]:
    """Run the demo scenarios into this server's database. Only available in demo mode;
    the resulting project is labelled environment=demo."""
    if not ctx.settings.demo_mode:
        from evalforge.errors import AuthorizationError

        raise AuthorizationError("demo seeding is only available when EVALFORGE_DEMO_MODE=true")
    import tempfile
    from pathlib import Path

    from evalforge.demo.scenarios import run_all

    workdir = Path(tempfile.mkdtemp(prefix="evalforge-demo-"))
    url = ctx.settings.resolved_database_url()
    ctx.jobs.submit("demo-seed", lambda: run_all(workdir, database_url=url))
    return {"status": "seeding", "project": "evalforge-demo"}


@router.get("/audit")
def audit(
    ctx: Ctx,
    principal: CurrentPrincipal,
    project_id: str | None = None,
    limit: int = Query(100, ge=1, le=500),
) -> list[dict[str, Any]]:
    if project_id:
        return ctx.access.audit_events(load_project(ctx, principal, project_id).id, limit)
    if not principal.is_admin:
        return []
    return ctx.access.audit_events(None, limit)
