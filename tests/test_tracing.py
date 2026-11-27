import asyncio

import pytest

from evalforge.tracing.analysis import ToolPolicy, analyze_trace
from evalforge.tracing.models import Span, Trace, to_otel_attributes
from evalforge.tracing.recorder import Tracer


def test_nested_spans_parenting_and_errors():
    tracer = Tracer()
    with pytest.raises(RuntimeError), tracer.trace("agent", input="hi") as t:
        with t.span("plan", kind="agent") as plan:
            with t.llm("think", model="m", input_tokens=10, output_tokens=5):
                pass
            with t.tool("search", args={"q": "x"}) as s:
                s.tool_result = ["r1"]
        with t.tool("broken"):
            raise RuntimeError("tool exploded")
    trace = tracer.traces[0]
    by_name = {s.name: s for s in trace.spans}
    assert by_name["think"].parent_span_id == plan.span_id
    assert by_name["search"].parent_span_id == plan.span_id
    assert by_name["plan"].parent_span_id is None
    assert "exploded" in by_name["broken"].error
    assert trace.status == "error" and all(s.ended_at for s in trace.spans)


async def test_async_spans_keep_correct_parents():
    tracer = Tracer()
    with tracer.trace("async-agent") as t, t.span("root") as root:

        async def call(i):
            with t.tool(f"tool{i}"):
                await asyncio.sleep(0.01)

        await asyncio.gather(call(1), call(2))
    spans = {s.name: s for s in tracer.traces[0].spans}
    assert spans["tool1"].parent_span_id == root.span_id
    assert spans["tool2"].parent_span_id == root.span_id


def test_analysis_detects_loops_failures_and_policy_violations():
    trace = Trace(name="t")
    for _ in range(5):
        trace.spans.append(
            Span(
                name="search",
                kind="tool",
                tool_name="search",
                tool_args={"q": "same"},
                cost_usd=0.001,
            )
        )
    trace.spans.append(Span(name="pay", kind="tool", tool_name="transfer_funds", error="denied"))
    trace.spans.append(Span(name="refund", kind="tool", tool_name="issue_refund"))
    a = analyze_trace(
        trace,
        ToolPolicy(
            allowed_tools=["search", "issue_refund"],
            approval_required=["issue_refund"],
            max_tool_calls=5,
        ),
    )
    types = {i.type for i in a.issues}
    assert {
        "repeated_tool_call",
        "tool_failed",
        "unauthorized_tool",
        "approval_bypass",
        "excessive_tool_usage",
    } <= types
    assert a.failed_tools == ["transfer_funds"] and a.tool_calls == 7
    assert a.total_cost_usd == pytest.approx(0.005)


def test_otel_mapping():
    attrs = to_otel_attributes(
        Span(name="x", kind="llm", model="m", input_tokens=3, attributes={"k": 1})
    )
    assert attrs["gen_ai.request.model"] == "m" and attrs["gen_ai.usage.input_tokens"] == 3
    assert attrs["evalforge.attr.k"] == 1
