"""Agent trace ingestion and retrieval."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from evalforge.errors import NotFoundError
from evalforge.services.projects import ProjectService
from evalforge.storage.db import Database
from evalforge.storage.models import AgentSpan, AgentTrace
from evalforge.tracing.analysis import ToolPolicy, analyze_trace
from evalforge.tracing.models import Span, Trace
from evalforge.utils.redact import redact_mapping


def _row_to_trace(row: AgentTrace) -> Trace:
    return Trace(
        trace_id=row.trace_id,
        run_id=row.run_id,
        name=row.name,
        status=row.status,  # type: ignore[arg-type]
        input=row.input,
        output=row.output,
        started_at=row.started_at,
        ended_at=row.ended_at,
        attributes=row.attributes or {},
        spans=[
            Span(
                span_id=sp.span_id,
                parent_span_id=sp.parent_span_id,
                name=sp.name,
                kind=sp.kind,  # type: ignore[arg-type]
                started_at=sp.started_at,
                ended_at=sp.ended_at,
                input=sp.input,
                output=sp.output,
                model=sp.model,
                tool_name=sp.tool_name,
                tool_args=sp.tool_args,
                tool_result=sp.tool_result,
                error=sp.error,
                input_tokens=sp.input_tokens,
                output_tokens=sp.output_tokens,
                cost_usd=sp.cost_usd,
                attributes=sp.attributes or {},
            )
            for sp in row.spans
        ],
    )


class TraceService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def ingest(self, project_ref: str, trace: Trace) -> str:
        with self.db.session() as s:
            project = ProjectService(s).get(project_ref)
            row = AgentTrace(
                project_id=project.id,
                trace_id=trace.trace_id,
                run_id=trace.run_id,
                name=trace.name,
                status=trace.status,
                input=redact_mapping(trace.input),
                output=redact_mapping(trace.output),
                started_at=trace.started_at,
                ended_at=trace.ended_at,
                attributes=redact_mapping(trace.attributes),
            )
            row.spans = [
                AgentSpan(
                    span_id=sp.span_id,
                    parent_span_id=sp.parent_span_id,
                    name=sp.name,
                    kind=sp.kind,
                    started_at=sp.started_at,
                    ended_at=sp.ended_at,
                    input=redact_mapping(sp.input),
                    output=redact_mapping(sp.output),
                    model=sp.model,
                    tool_name=sp.tool_name,
                    tool_args=redact_mapping(sp.tool_args),
                    tool_result=redact_mapping(sp.tool_result),
                    error=sp.error,
                    input_tokens=sp.input_tokens,
                    output_tokens=sp.output_tokens,
                    cost_usd=sp.cost_usd,
                    attributes=redact_mapping(sp.attributes),
                )
                for sp in trace.spans
            ]
            s.add(row)
            s.flush()
            return row.id

    def list(
        self,
        project_id: str | None = None,
        *,
        project_ids: list[str] | None = None,
        offset: int = 0,
        limit: int = 50,
        status: str | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        with self.db.session() as s:
            q = select(AgentTrace)
            if project_id:
                q = q.where(AgentTrace.project_id == project_id)
            if project_ids is not None:
                q = q.where(AgentTrace.project_id.in_(project_ids))
            if status:
                q = q.where(AgentTrace.status == status)
            total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
            rows = s.scalars(
                q.options(selectinload(AgentTrace.spans))
                .order_by(AgentTrace.started_at.desc())
                .offset(offset)
                .limit(limit)
            )
            out = []
            for r in rows:
                tools = [sp for sp in r.spans if sp.kind == "tool"]
                out.append(
                    {
                        "id": r.id,
                        "project_id": r.project_id,
                        "trace_id": r.trace_id,
                        "run_id": r.run_id,
                        "name": r.name,
                        "status": r.status,
                        "started_at": r.started_at,
                        "ended_at": r.ended_at,
                        "duration_ms": (
                            (r.ended_at - r.started_at).total_seconds() * 1000
                            if r.ended_at
                            else None
                        ),
                        "span_count": len(r.spans),
                        "tool_calls": len(tools),
                        "errors": sum(1 for sp in r.spans if sp.error),
                        "cost_usd": round(sum(sp.cost_usd for sp in r.spans), 8),
                    }
                )
            return out, total

    def get(self, trace_pk: str) -> tuple[str, Trace]:
        with self.db.session() as s:
            row = s.scalar(
                select(AgentTrace)
                .where(AgentTrace.id == trace_pk)
                .options(selectinload(AgentTrace.spans))
            )
            if row is None:
                row = s.scalar(
                    select(AgentTrace)
                    .where(AgentTrace.trace_id == trace_pk)
                    .options(selectinload(AgentTrace.spans))
                )
            if row is None:
                raise NotFoundError(f"trace '{trace_pk}' not found")
            return row.project_id, _row_to_trace(row)

    def analyze(self, trace_pk: str, policy: ToolPolicy | None = None) -> dict[str, Any]:
        _, trace = self.get(trace_pk)
        return analyze_trace(trace, policy).model_dump(mode="json")
