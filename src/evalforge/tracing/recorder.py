"""SDK API for recording agent traces from any framework.

Usage::

    tracer = Tracer()
    with tracer.trace("support-agent", input=question) as t:
        with t.span("plan", kind="llm", model="gpt-x") as s:
            s.output = "..."
            s.input_tokens = 120
        with t.tool("lookup_order", args={"id": 42}) as s:
            s.tool_result = {"status": "shipped"}
    tracer.traces  # -> [Trace]

Spans nest automatically via ``contextvars`` so parent/child links are correct even
across ``await`` boundaries.
"""

from __future__ import annotations

import contextvars
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from evalforge.core.models import utcnow
from evalforge.tracing.models import Span, SpanKind, Trace

_current_span: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "evalforge_current_span", default=None
)


class ActiveTrace:
    def __init__(self, trace: Trace) -> None:
        self.trace = trace

    @contextmanager
    def span(self, name: str, *, kind: SpanKind = "custom", **fields: Any) -> Iterator[Span]:
        span = Span(name=name, kind=kind, parent_span_id=_current_span.get(), **fields)
        self.trace.spans.append(span)
        token = _current_span.set(span.span_id)
        try:
            yield span
        except Exception as exc:
            span.error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            span.ended_at = utcnow()
            _current_span.reset(token)

    def tool(self, tool_name: str, *, args: Any = None, **fields: Any):  # type: ignore[no-untyped-def]
        return self.span(tool_name, kind="tool", tool_name=tool_name, tool_args=args, **fields)

    def llm(self, name: str, *, model: str | None = None, **fields: Any):  # type: ignore[no-untyped-def]
        return self.span(name, kind="llm", model=model, **fields)


class Tracer:
    def __init__(self, sink: Callable[[Trace], None] | None = None) -> None:
        self.traces: list[Trace] = []
        self._sink = sink

    @contextmanager
    def trace(
        self, name: str, *, input: Any = None, run_id: str | None = None, **attributes: Any
    ) -> Iterator[ActiveTrace]:
        trace = Trace(name=name, input=input, run_id=run_id, attributes=attributes)
        active = ActiveTrace(trace)
        token = _current_span.set(None)
        try:
            yield active
        except Exception:
            trace.status = "error"
            raise
        finally:
            trace.ended_at = utcnow()
            if any(s.error for s in trace.spans):
                trace.status = "error"
            _current_span.reset(token)
            self.traces.append(trace)
            if self._sink is not None:
                self._sink(trace)
