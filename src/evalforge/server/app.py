"""FastAPI application factory."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from evalforge.config import Settings, get_settings
from evalforge.errors import (
    AuthorizationError,
    ConfigurationError,
    ConflictError,
    DatasetValidationError,
    EvalForgeError,
    NotFoundError,
)
from evalforge.server.deps import AppContext, Unauthenticated
from evalforge.server.jobs import JobManager
from evalforge.server.routers import (
    datasets,
    experiments,
    meta,
    projects,
    regressions,
    security,
    traces,
)
from evalforge.server.security import (
    BodySizeLimitMiddleware,
    RateLimiter,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
)
from evalforge.services.access import AccessService
from evalforge.storage.db import Database
from evalforge.utils.logging import configure_logging, get_logger
from evalforge.utils.redact import redact_text
from evalforge.version import __version__

log = get_logger("server")

_STATUS: list[tuple[type[Exception], int, str]] = [
    (Unauthenticated, 401, "unauthenticated"),
    (AuthorizationError, 403, "forbidden"),
    (NotFoundError, 404, "not_found"),
    (ConflictError, 409, "conflict"),
    (DatasetValidationError, 422, "invalid_dataset"),
    (ConfigurationError, 400, "invalid_configuration"),
]


def _error(status: int, type_: str, message: str, details: Any = None) -> JSONResponse:
    body: dict[str, Any] = {"error": {"type": type_, "message": redact_text(message)}}
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(body, status_code=status)


def _dashboard_dir() -> Path | None:
    for candidate in (
        Path(__file__).resolve().parents[3] / "web" / "dist",
        Path(__file__).resolve().parent / "static",
    ):
        if (candidate / "index.html").is_file():
            return candidate
    return None


def create_app(settings: Settings | None = None, *, database: Database | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.json_logs)
    db = database or Database(settings.resolved_database_url())
    if database is None:
        db.upgrade()
    if settings.auth_mode == "disabled":
        log.warning("API authentication is DISABLED — only use this on localhost")

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
        app.state.ctx = AppContext(
            settings=settings, db=db, jobs=JobManager(), access=AccessService(db)
        )
        yield
        await app.state.ctx.jobs.shutdown()

    app = FastAPI(
        title="EvalForge API",
        version=__version__,
        description="Evaluation, security testing and regression gating for AI applications.",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )

    @app.exception_handler(EvalForgeError)
    async def evalforge_error(_req: Request, exc: EvalForgeError) -> JSONResponse:
        for cls, status, type_ in _STATUS:
            if isinstance(exc, cls):
                details = exc.errors[:50] if isinstance(exc, DatasetValidationError) else None
                return _error(status, type_, str(exc).split("\n")[0], details)
        return _error(500, "evalforge_error", str(exc))

    @app.exception_handler(RequestValidationError)
    async def validation_error(_req: Request, exc: RequestValidationError) -> JSONResponse:
        details = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()[:50]]
        return _error(422, "validation_error", "request validation failed", details)

    @app.exception_handler(Exception)
    async def unhandled(_req: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error")
        return _error(500, "internal_error", "internal server error")  # never leak internals

    for r in (
        meta.router,
        projects.router,
        datasets.router,
        experiments.router,
        security.router,
        traces.router,
        regressions.router,
    ):
        app.include_router(r, prefix="/api/v1")

    dist = _dashboard_dir()
    if dist is not None:

        @app.get("/{path:path}", include_in_schema=False)
        async def dashboard(path: str) -> FileResponse:
            target = (dist / path).resolve()
            if path and target.is_file() and dist in target.parents:
                return FileResponse(target)
            return FileResponse(dist / "index.html")

    # Middleware order: outermost added last.
    app.add_middleware(RateLimitMiddleware, limiter=RateLimiter(settings.rate_limit_per_minute))  # type: ignore[arg-type]
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_request_bytes)  # type: ignore[arg-type]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "X-API-Key", "Content-Type"],
    )
    app.add_middleware(SecurityHeadersMiddleware)  # type: ignore[arg-type]
    return app
