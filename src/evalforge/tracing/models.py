"""Framework-agnostic trace format.

Field names map onto OpenTelemetry GenAI semantic conventions where they exist
(see :func:`to_otel_attributes`) so traces can be exported to OTel backends.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from evalforge.core.models import utcnow

SpanKind = Literal["agent", "llm", "tool", "retrieval", "custom"]


def new_id() -> str:
    return uuid.uuid4().hex[:16]


class Span(BaseModel):
    span_id: str = Field(default_factory=new_id)
    parent_span_id: str | None = None
    name: str
    kind: SpanKind = "custom"
    started_at: datetime = Field(default_factory=utcnow)
    ended_at: datetime | None = None
    input: Any = None
    output: Any = None
    model: str | None = None
    tool_name: str | None = None
    tool_args: Any = None
    tool_result: Any = None
    error: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    attributes: dict[str, Any] = Field(default_factory=dict)

    @property
    def latency_ms(self) -> float | None:
        if self.ended_at is None:
            return None
        return (self.ended_at - self.started_at).total_seconds() * 1000


class Trace(BaseModel):
    trace_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    run_id: str | None = None
    name: str
    status: Literal["ok", "error"] = "ok"
    input: Any = None
    output: Any = None
    started_at: datetime = Field(default_factory=utcnow)
    ended_at: datetime | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    spans: list[Span] = Field(default_factory=list)

    @field_validator("spans")
    @classmethod
    def _limit_spans(cls, v: list[Span]) -> list[Span]:
        if len(v) > 10_000:
            raise ValueError("a trace may contain at most 10000 spans")
        return v


def to_otel_attributes(span: Span) -> dict[str, Any]:
    attrs: dict[str, Any] = {"evalforge.span.kind": span.kind}
    if span.model:
        attrs["gen_ai.request.model"] = span.model
    if span.input_tokens:
        attrs["gen_ai.usage.input_tokens"] = span.input_tokens
    if span.output_tokens:
        attrs["gen_ai.usage.output_tokens"] = span.output_tokens
    if span.tool_name:
        attrs["gen_ai.tool.name"] = span.tool_name
    if span.error:
        attrs["error.type"] = span.error[:200]
    attrs.update({f"evalforge.attr.{k}": v for k, v in span.attributes.items()})
    return attrs
