"""Project, provider and model configuration management."""

from __future__ import annotations

import builtins
import re
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from evalforge.core.models import ModelConfig, ProviderSpec
from evalforge.errors import ConflictError, NotFoundError
from evalforge.storage.models import ModelConfiguration, Project, ProviderConfiguration
from evalforge.utils.redact import redact_mapping

_SLUG = re.compile(r"^[a-z0-9][a-z0-9\-]{0,98}[a-z0-9]$|^[a-z0-9]$")


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return slug[:100] or "project"


def project_dict(p: Project) -> dict[str, Any]:
    return {
        "id": p.id,
        "slug": p.slug,
        "name": p.name,
        "description": p.description,
        "environment": p.environment,
        "settings": p.settings or {},
        "created_at": p.created_at,
        "updated_at": p.updated_at,
    }


def provider_dict(p: ProviderConfiguration) -> dict[str, Any]:
    import os

    return {
        "id": p.id,
        "name": p.name,
        "type": p.type,
        "base_url": p.base_url,
        "api_key_env": p.api_key_env,
        # Only whether the variable is set is ever reported, never its value.
        "api_key_configured": bool(p.api_key_env and os.environ.get(p.api_key_env)),
        "timeout_s": p.timeout_s,
        # Options may contain user-supplied headers; never echo secret-looking values.
        "options": redact_mapping(p.options or {}),
    }


class ProjectService:
    def __init__(self, session: Session) -> None:
        self.s = session

    def create(
        self,
        name: str,
        *,
        slug: str | None = None,
        description: str = "",
        environment: str = "development",
        settings: dict[str, Any] | None = None,
    ) -> Project:
        slug = slug or slugify(name)
        if not _SLUG.match(slug):
            raise ConflictError(f"invalid project slug '{slug}' (lowercase letters, digits, '-')")
        if self.s.scalar(select(Project).where(Project.slug == slug)):
            raise ConflictError(f"project '{slug}' already exists")
        project = Project(
            slug=slug,
            name=name,
            description=description,
            environment=environment,
            settings=settings or {},
        )
        self.s.add(project)
        self.s.flush()
        return project

    def get(self, ref: str) -> Project:
        project = self.s.scalar(select(Project).where(or_(Project.id == ref, Project.slug == ref)))
        if project is None:
            raise NotFoundError(f"project '{ref}' not found")
        return project

    def get_or_create(self, ref: str, **kw: Any) -> Project:
        try:
            return self.get(ref)
        except NotFoundError:
            return self.create(kw.pop("name", ref), slug=slugify(ref), **kw)

    def list(self, *, ids: builtins.list[str] | None = None) -> builtins.list[Project]:
        q = select(Project).order_by(Project.created_at.desc())
        if ids is not None:
            q = q.where(Project.id.in_(ids))
        return list(self.s.scalars(q))

    def update(self, ref: str, **fields: Any) -> Project:
        project = self.get(ref)
        for key in ("name", "description", "environment", "settings"):
            if fields.get(key) is not None:
                setattr(project, key, fields[key])
        self.s.flush()
        return project

    def delete(self, ref: str) -> None:
        self.s.delete(self.get(ref))
        self.s.flush()

    # ------------------------------------------------------------------ providers

    def upsert_provider(self, project: Project, spec: ProviderSpec) -> ProviderConfiguration:
        row = self.s.scalar(
            select(ProviderConfiguration).where(
                ProviderConfiguration.project_id == project.id,
                ProviderConfiguration.name == spec.name,
            )
        )
        if row is None:
            row = ProviderConfiguration(project_id=project.id, name=spec.name)
            self.s.add(row)
        row.type, row.base_url, row.api_key_env = spec.type, spec.base_url, spec.api_key_env
        row.timeout_s, row.options = spec.timeout_s, spec.options
        self.s.flush()
        return row

    def providers(self, project: Project) -> builtins.list[ProviderConfiguration]:
        return list(
            self.s.scalars(
                select(ProviderConfiguration)
                .where(ProviderConfiguration.project_id == project.id)
                .order_by(ProviderConfiguration.name)
            )
        )

    def provider_spec(self, project: Project, name: str) -> ProviderSpec:
        row = self.s.scalar(
            select(ProviderConfiguration).where(
                ProviderConfiguration.project_id == project.id, ProviderConfiguration.name == name
            )
        )
        if row is None:
            raise NotFoundError(f"provider '{name}' not configured in project '{project.slug}'")
        return ProviderSpec(
            name=row.name,
            type=row.type,
            base_url=row.base_url,
            api_key_env=row.api_key_env,
            timeout_s=row.timeout_s,
            options=row.options or {},
        )

    def delete_provider(self, project: Project, name: str) -> None:
        row = self.s.scalar(
            select(ProviderConfiguration).where(
                ProviderConfiguration.project_id == project.id, ProviderConfiguration.name == name
            )
        )
        if row is None:
            raise NotFoundError(f"provider '{name}' not found")
        self.s.delete(row)

    # ------------------------------------------------------------------ models

    def upsert_model(self, project: Project, model: ModelConfig) -> ModelConfiguration:
        self.provider_spec(project, model.provider)  # must reference a configured provider
        row = self.s.scalar(
            select(ModelConfiguration).where(
                ModelConfiguration.project_id == project.id, ModelConfiguration.name == model.name
            )
        )
        if row is None:
            row = ModelConfiguration(project_id=project.id, name=model.name)
            self.s.add(row)
        row.config = model.model_dump(mode="json")
        self.s.flush()
        return row

    def models(self, project: Project) -> builtins.list[ModelConfig]:
        rows = self.s.scalars(
            select(ModelConfiguration)
            .where(ModelConfiguration.project_id == project.id)
            .order_by(ModelConfiguration.name)
        )
        return [ModelConfig.model_validate(r.config) for r in rows]

    def model(self, project: Project, name: str) -> ModelConfig:
        row = self.s.scalar(
            select(ModelConfiguration).where(
                ModelConfiguration.project_id == project.id, ModelConfiguration.name == name
            )
        )
        if row is None:
            raise NotFoundError(f"model configuration '{name}' not found in '{project.slug}'")
        return ModelConfig.model_validate(row.config)

    def delete_model(self, project: Project, name: str) -> None:
        row = self.s.scalar(
            select(ModelConfiguration).where(
                ModelConfiguration.project_id == project.id, ModelConfiguration.name == name
            )
        )
        if row is None:
            raise NotFoundError(f"model '{name}' not found")
        self.s.delete(row)
