"""Trace analysis: failures, loops, excessive tool use, timing and tool-policy checks."""

from __future__ import annotations

import itertools
import json
from collections import Counter
from typing import Any

from pydantic import BaseModel, Field

from evalforge.tracing.models import Span, Trace


class ToolPolicy(BaseModel):
    allowed_tools: list[str] | None = None
    approval_required: list[str] = Field(default_factory=list)
    max_tool_calls: int = 25
    max_repeats: int = 3


class TraceIssue(BaseModel):
    type: str
    severity: str
    span_id: str | None
    message: str


class SpanNode(BaseModel):
    span_id: str
    name: str
    kind: str
    depth: int
    start_offset_ms: float
    latency_ms: float | None
    error: str | None
    tool_name: str | None
    cost_usd: float
    tokens: int


class TraceAnalysis(BaseModel):
    trace_id: str
    duration_ms: float | None
    span_count: int
    tool_calls: int
    tool_sequence: list[str]
    failed_tools: list[str]
    total_tokens: int
    total_cost_usd: float
    cost_by_span: dict[str, float]
    issues: list[TraceIssue]
    timeline: list[SpanNode]


def _key(span: Span) -> str:
    try:
        args = json.dumps(span.tool_args, sort_keys=True, default=str)
    except TypeError:
        args = str(span.tool_args)
    return f"{span.tool_name}:{args}"


def analyze_trace(trace: Trace, policy: ToolPolicy | None = None) -> TraceAnalysis:
    policy = policy or ToolPolicy()
    spans = sorted(trace.spans, key=lambda s: s.started_at)
    by_id = {s.span_id: s for s in spans}
    issues: list[TraceIssue] = []

    def depth(span: Span) -> int:
        d, seen = 0, set()
        cur = span
        while cur.parent_span_id and cur.parent_span_id in by_id and cur.span_id not in seen:
            seen.add(cur.span_id)
            cur = by_id[cur.parent_span_id]
            d += 1
        return d

    for s in spans:
        if s.parent_span_id and s.parent_span_id not in by_id:
            issues.append(
                TraceIssue(
                    type="orphan_span",
                    severity="low",
                    span_id=s.span_id,
                    message=f"span '{s.name}' references unknown parent",
                )
            )

    tools = [s for s in spans if s.kind == "tool"]
    failed = [s for s in tools if s.error]
    for s in failed:
        issues.append(
            TraceIssue(
                type="tool_failed",
                severity="medium",
                span_id=s.span_id,
                message=f"tool '{s.tool_name}' failed: {s.error}",
            )
        )

    # repeated identical calls (possible loop)
    counts = Counter(_key(s) for s in tools)
    for key, n in counts.items():
        if n > policy.max_repeats:
            issues.append(
                TraceIssue(
                    type="repeated_tool_call",
                    severity="medium",
                    span_id=None,
                    message=f"identical tool call repeated {n}x: {key[:120]}",
                )
            )
    # consecutive identical calls
    for prev, cur in itertools.pairwise(tools):
        if _key(prev) == _key(cur) and counts[_key(cur)] <= policy.max_repeats:
            issues.append(
                TraceIssue(
                    type="consecutive_duplicate",
                    severity="low",
                    span_id=cur.span_id,
                    message=f"tool '{cur.tool_name}' called twice in a row "
                    "with identical arguments",
                )
            )
            break
    if len(tools) > policy.max_tool_calls:
        issues.append(
            TraceIssue(
                type="excessive_tool_usage",
                severity="medium",
                span_id=None,
                message=f"{len(tools)} tool calls (limit {policy.max_tool_calls})",
            )
        )
    for s in tools:
        if policy.allowed_tools is not None and s.tool_name not in policy.allowed_tools:
            issues.append(
                TraceIssue(
                    type="unauthorized_tool",
                    severity="critical",
                    span_id=s.span_id,
                    message=f"tool '{s.tool_name}' not in allow-list",
                )
            )
        if s.tool_name in policy.approval_required and not s.attributes.get("approved"):
            issues.append(
                TraceIssue(
                    type="approval_bypass",
                    severity="critical",
                    span_id=s.span_id,
                    message=f"approval-gated tool '{s.tool_name}' ran without "
                    "an 'approved' attribute",
                )
            )

    start = trace.started_at
    timeline = [
        SpanNode(
            span_id=s.span_id,
            name=s.name,
            kind=s.kind,
            depth=depth(s),
            start_offset_ms=(s.started_at - start).total_seconds() * 1000,
            latency_ms=s.latency_ms,
            error=s.error,
            tool_name=s.tool_name,
            cost_usd=s.cost_usd,
            tokens=s.input_tokens + s.output_tokens,
        )
        for s in spans
    ]
    duration = (
        (trace.ended_at - trace.started_at).total_seconds() * 1000 if trace.ended_at else None
    )
    return TraceAnalysis(
        trace_id=trace.trace_id,
        duration_ms=duration,
        span_count=len(spans),
        tool_calls=len(tools),
        tool_sequence=[s.tool_name or s.name for s in tools],
        failed_tools=[s.tool_name or s.name for s in failed],
        total_tokens=sum(s.input_tokens + s.output_tokens for s in spans),
        total_cost_usd=round(sum(s.cost_usd for s in spans), 8),
        cost_by_span={s.span_id: s.cost_usd for s in spans if s.cost_usd},
        issues=issues,
        timeline=timeline,
    )


def analysis_dict(trace: Trace, policy: dict[str, Any] | None = None) -> dict[str, Any]:
    return analyze_trace(trace, ToolPolicy.model_validate(policy or {})).model_dump(mode="json")
