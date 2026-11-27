from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from evalforge.errors import AuthorizationError
from evalforge.server.deps import Ctx, CurrentPrincipal, load_project
from evalforge.server.schemas import ModelIn, ProjectCreate, ProjectUpdate, ProviderIn
from evalforge.services.projects import ProjectService, project_dict, provider_dict

router = APIRouter(prefix="/projects", tags=["projects"])


@router.get("")
def list_projects(ctx: Ctx, principal: CurrentPrincipal) -> list[dict[str, Any]]:
    with ctx.db.session() as s:
        return [project_dict(p) for p in ProjectService(s).list(ids=principal.project_ids())]


@router.post("", status_code=201)
def create_project(body: ProjectCreate, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    if not principal.is_admin:
        raise AuthorizationError("only admin keys can create projects")
    with ctx.db.session() as s:
        p = ProjectService(s).create(
            body.name,
            slug=body.slug,
            description=body.description,
            environment=body.environment,
            settings=body.settings,
        )
        data = project_dict(p)
    ctx.access.audit(principal.name, "project.create", project_id=data["id"], target=data["slug"])
    return data


@router.get("/{project_id}")
def get_project(project_id: str, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    project = load_project(ctx, principal, project_id)
    with ctx.db.session() as s:
        ps = ProjectService(s)
        p = ps.get(project.id)
        return {
            **project_dict(p),
            "providers": [provider_dict(x) for x in ps.providers(p)],
            "models": [m.model_dump(mode="json") for m in ps.models(p)],
        }


@router.patch("/{project_id}")
def update_project(
    project_id: str, body: ProjectUpdate, ctx: Ctx, principal: CurrentPrincipal
) -> dict[str, Any]:
    project = load_project(ctx, principal, project_id)
    with ctx.db.session() as s:
        data = project_dict(ProjectService(s).update(project.id, **body.model_dump()))
    ctx.access.audit(
        principal.name,
        "project.update",
        project_id=project.id,
        details=body.model_dump(exclude_none=True),
    )
    return data


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: str, ctx: Ctx, principal: CurrentPrincipal) -> None:
    project = load_project(ctx, principal, project_id)
    if not principal.is_admin:
        raise AuthorizationError("only admin keys can delete projects")
    with ctx.db.session() as s:
        ProjectService(s).delete(project.id)
    ctx.access.audit(principal.name, "project.delete", project_id=project.id, target=project.slug)


@router.put("/{project_id}/providers/{name}")
def upsert_provider(
    project_id: str, name: str, body: ProviderIn, ctx: Ctx, principal: CurrentPrincipal
) -> dict[str, Any]:
    project = load_project(ctx, principal, project_id)
    spec = body.model_copy(update={"name": name})
    with ctx.db.session() as s:
        ps = ProjectService(s)
        data = provider_dict(ps.upsert_provider(ps.get(project.id), spec))
    ctx.access.audit(
        principal.name,
        "provider.upsert",
        project_id=project.id,
        target=name,
        details={"type": spec.type, "api_key_env": spec.api_key_env},
    )
    return data


@router.delete("/{project_id}/providers/{name}", status_code=204)
def delete_provider(project_id: str, name: str, ctx: Ctx, principal: CurrentPrincipal) -> None:
    project = load_project(ctx, principal, project_id)
    with ctx.db.session() as s:
        ps = ProjectService(s)
        ps.delete_provider(ps.get(project.id), name)
    ctx.access.audit(principal.name, "provider.delete", project_id=project.id, target=name)


@router.put("/{project_id}/models/{name}")
def upsert_model(
    project_id: str, name: str, body: ModelIn, ctx: Ctx, principal: CurrentPrincipal
) -> dict[str, Any]:
    project = load_project(ctx, principal, project_id)
    cfg = body.model_copy(update={"name": name})
    with ctx.db.session() as s:
        ps = ProjectService(s)
        ps.upsert_model(ps.get(project.id), cfg)
    ctx.access.audit(principal.name, "model.upsert", project_id=project.id, target=name)
    return cfg.model_dump(mode="json")


@router.delete("/{project_id}/models/{name}", status_code=204)
def delete_model(project_id: str, name: str, ctx: Ctx, principal: CurrentPrincipal) -> None:
    project = load_project(ctx, principal, project_id)
    with ctx.db.session() as s:
        ps = ProjectService(s)
        ps.delete_model(ps.get(project.id), name)
    ctx.access.audit(principal.name, "model.delete", project_id=project.id, target=name)
