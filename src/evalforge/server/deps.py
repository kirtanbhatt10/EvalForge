"""FastAPI dependencies: database, services, authentication and project authorization."""

from __future__ import annotations

import hmac
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request

from evalforge.config import Settings
from evalforge.errors import AuthorizationError, NotFoundError
from evalforge.server.jobs import JobManager
from evalforge.services.access import AccessService, Principal
from evalforge.services.projects import ProjectService
from evalforge.storage.db import Database
from evalforge.storage.models import Project


@dataclass
class AppContext:
    settings: Settings
    db: Database
    jobs: JobManager
    access: AccessService


def get_ctx(request: Request) -> AppContext:
    return request.app.state.ctx  # type: ignore[no-any-return]


Ctx = Annotated[AppContext, Depends(get_ctx)]


class Unauthenticated(AuthorizationError):
    """Missing or invalid credentials (HTTP 401)."""


def get_principal(
    ctx: Ctx,
    authorization: Annotated[str | None, Header()] = None,
    x_api_key: Annotated[str | None, Header()] = None,
) -> Principal:
    if ctx.settings.auth_mode == "disabled":
        return Principal("local", ["admin"])
    token = x_api_key
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        raise Unauthenticated("missing API key (Authorization: Bearer <key> or X-API-Key)")
    admin = ctx.settings.admin_api_key
    if admin and hmac.compare_digest(token.encode(), admin.encode()):
        return Principal("admin-key", ["admin"])
    principal = ctx.access.verify(token)
    if principal is None:
        raise Unauthenticated("invalid or revoked API key")
    return principal


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]


def require_admin(principal: CurrentPrincipal) -> Principal:
    if not principal.is_admin:
        raise AuthorizationError("admin scope required")
    return principal


AdminPrincipal = Annotated[Principal, Depends(require_admin)]


def load_project(ctx: AppContext, principal: Principal, ref: str) -> Project:
    """Fetch a project the caller may access. Inaccessible projects look like 404s so
    their existence is not revealed across tenants."""
    with ctx.db.session() as s:
        project = ProjectService(s).get(ref)
        if not principal.can_access(project.id):
            raise NotFoundError(f"project '{ref}' not found")
        s.expunge(project)
        return project
