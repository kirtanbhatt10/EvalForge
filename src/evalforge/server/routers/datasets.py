from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Query
from fastapi.responses import PlainTextResponse

from evalforge.datasets.io import dump_json, dump_jsonl, parse_json, parse_jsonl, validate_cases
from evalforge.errors import NotFoundError
from evalforge.server.deps import Ctx, CurrentPrincipal, load_project
from evalforge.server.schemas import (
    DatasetCreate,
    DatasetDuplicate,
    DatasetImport,
    DatasetVersionCreate,
    Page,
)
from evalforge.services.datasets import DatasetService, dataset_dict, version_dict
from evalforge.services.projects import ProjectService
from evalforge.storage.models import Dataset

router = APIRouter(prefix="/datasets", tags=["datasets"])


def _load(ctx: Ctx, principal: CurrentPrincipal, dataset_id: str) -> Dataset:
    with ctx.db.session() as s:
        ds = s.get(Dataset, dataset_id)
        if ds is None or not principal.can_access(ds.project_id):
            raise NotFoundError(f"dataset '{dataset_id}' not found")
        s.expunge(ds)
        return ds


@router.get("")
def list_datasets(
    ctx: Ctx, principal: CurrentPrincipal, project_id: str = Query(...)
) -> list[dict[str, Any]]:
    project = load_project(ctx, principal, project_id)
    with ctx.db.session() as s:
        return [dataset_dict(d) for d in DatasetService(s).list(ProjectService(s).get(project.id))]


@router.post("", status_code=201)
def create_dataset(body: DatasetCreate, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    project = load_project(ctx, principal, body.project_id)
    cases = validate_cases(
        body.cases,
        max_cases=ctx.settings.max_dataset_cases,
        max_case_bytes=ctx.settings.max_case_bytes,
    )
    with ctx.db.session() as s:
        ds = DatasetService(s).create(
            ProjectService(s).get(project.id),
            body.name,
            cases,
            description=body.description,
            kind=body.kind,
        )
        data = dataset_dict(ds)
    ctx.access.audit(
        principal.name,
        "dataset.create",
        project_id=project.id,
        target=body.name,
        details={"cases": len(cases)},
    )
    return data


@router.get("/{dataset_id}")
def get_dataset(dataset_id: str, ctx: Ctx, principal: CurrentPrincipal) -> dict[str, Any]:
    ds = _load(ctx, principal, dataset_id)
    with ctx.db.session() as s:
        return dataset_dict(s.get(Dataset, ds.id))  # type: ignore[arg-type]


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: str, ctx: Ctx, principal: CurrentPrincipal) -> None:
    ds = _load(ctx, principal, dataset_id)
    with ctx.db.session() as s:
        s.delete(s.get(Dataset, ds.id))
    ctx.access.audit(principal.name, "dataset.delete", project_id=ds.project_id, target=ds.name)


@router.get("/{dataset_id}/versions")
def list_versions(dataset_id: str, ctx: Ctx, principal: CurrentPrincipal) -> list[dict[str, Any]]:
    ds = _load(ctx, principal, dataset_id)
    with ctx.db.session() as s:
        return [version_dict(v) for v in s.get(Dataset, ds.id).versions]  # type: ignore[union-attr]


@router.post("/{dataset_id}/versions", status_code=201)
def add_version(
    dataset_id: str, body: DatasetVersionCreate, ctx: Ctx, principal: CurrentPrincipal
) -> dict[str, Any]:
    ds = _load(ctx, principal, dataset_id)
    with ctx.db.session() as s:
        v = DatasetService(s).add_version(s.get(Dataset, ds.id), body.cases, note=body.note)  # type: ignore[arg-type]
        data = version_dict(v)
    ctx.access.audit(
        principal.name,
        "dataset.version",
        project_id=ds.project_id,
        target=ds.name,
        details={"version": data["version"]},
    )
    return data


@router.post("/{dataset_id}/import", status_code=201)
def import_version(
    dataset_id: str, body: DatasetImport, ctx: Ctx, principal: CurrentPrincipal
) -> dict[str, Any]:
    ds = _load(ctx, principal, dataset_id)
    limits = {
        "max_cases": ctx.settings.max_dataset_cases,
        "max_case_bytes": ctx.settings.max_case_bytes,
    }
    cases = (
        parse_jsonl(body.content, **limits)
        if body.format == "jsonl"
        else parse_json(body.content, **limits)
    )
    with ctx.db.session() as s:
        row = s.get(Dataset, ds.id)
        assert row is not None
        v = DatasetService(s).add_version(
            row,
            cases,
            note=body.note or f"imported {body.format}",
        )
        return version_dict(v)


@router.post("/{dataset_id}/duplicate", status_code=201)
def duplicate(
    dataset_id: str, body: DatasetDuplicate, ctx: Ctx, principal: CurrentPrincipal
) -> dict[str, Any]:
    ds = _load(ctx, principal, dataset_id)
    with ctx.db.session() as s:
        new = DatasetService(s).duplicate(ProjectService(s).get(ds.project_id), ds.id, body.name)
        return dataset_dict(new)


@router.get("/{dataset_id}/cases")
def list_cases(
    dataset_id: str,
    ctx: Ctx,
    principal: CurrentPrincipal,
    version: int | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    search: str | None = Query(None, max_length=200),
    tag: str | None = Query(None, max_length=64),
) -> Page:
    ds = _load(ctx, principal, dataset_id)
    with ctx.db.session() as s:
        dss = DatasetService(s)
        v = dss.version(s.get(Dataset, ds.id), version)  # type: ignore[arg-type]
        cases, total = dss.page_cases(v, offset=offset, limit=limit, search=search, tag=tag)
        return Page(
            items=[c.model_dump(mode="json") for c in cases],
            total=total,
            offset=offset,
            limit=limit,
        )


@router.get("/{dataset_id}/export", response_class=PlainTextResponse)
def export(
    dataset_id: str,
    ctx: Ctx,
    principal: CurrentPrincipal,
    version: int | None = None,
    format: str = Query("jsonl", pattern="^(json|jsonl)$"),
) -> PlainTextResponse:
    ds = _load(ctx, principal, dataset_id)
    with ctx.db.session() as s:
        dss = DatasetService(s)
        v = dss.version(s.get(Dataset, ds.id), version)  # type: ignore[arg-type]
        cases = list(dss.iter_cases(v))
    body = dump_jsonl(cases) if format == "jsonl" else dump_json(cases)
    return PlainTextResponse(
        body,
        media_type="application/x-ndjson" if format == "jsonl" else "application/json",
        headers={"content-disposition": f'attachment; filename="{ds.name}-v{v.version}.{format}"'},
    )
