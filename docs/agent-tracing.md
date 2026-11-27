# Agent tracing (Agent Inspector)

EvalForge records agent runs in a framework-agnostic trace format and analyses them
for failures, loops, excessive tool use and policy violations.

## Recording

```python
from evalforge import EvalForge

forge = EvalForge(project="support-agent")
tracer = forge.tracer()          # completed traces are stored in the project

with tracer.trace("support-agent", input=question, run_id="ticket-1042") as t:
    with t.llm("plan", model="gpt-4o-mini", input_tokens=120, output_tokens=18) as s:
        s.output = plan
    with t.tool("lookup_order", args={"order_id": "1042"}) as s:
        s.tool_result = lookup_order("1042")
    with t.span("retrieve", kind="retrieval") as s:
        s.output = chunks
```

Spans nest automatically through `contextvars`, so parent/child links stay correct across
`await`. An exception inside a span records `error` on it and marks the trace `error`.

Remote mode: `Tracer(sink=remote_forge.record_trace)`, or `POST /api/v1/traces`.

## Trace format

| Trace | Span |
|---|---|
| `trace_id`, `run_id`, `name`, `status`, `input`, `output`, `started_at`, `ended_at`, `attributes`, `spans[]` | `span_id`, `parent_span_id`, `name`, `kind` (`agent`, `llm`, `tool`, `retrieval`, `custom`), `started_at`, `ended_at`, `input`, `output`, `model`, `tool_name`, `tool_args`, `tool_result`, `error`, `input_tokens`, `output_tokens`, `cost_usd`, `attributes` |

`evalforge.tracing.models.to_otel_attributes()` maps spans onto OpenTelemetry GenAI
attribute names (`gen_ai.request.model`, `gen_ai.usage.input_tokens`,
`gen_ai.tool.name`, `error.type`). Traces are capped at 10,000 spans. Secret-looking
values are redacted at ingestion.

## Analysis

`analyze_trace(trace, ToolPolicy(...))` returns duration, tool sequence, failed tools,
token and cost totals, cost per span, a timeline (depth, offset, latency) and issues:

| Issue | Severity | Trigger |
|---|---|---|
| `tool_failed` | medium | a tool span has an error |
| `repeated_tool_call` | medium | identical tool + arguments more than `max_repeats` times (default 3) |
| `consecutive_duplicate` | low | the same call twice in a row |
| `excessive_tool_usage` | medium | more than `max_tool_calls` tool spans (default 25) |
| `unauthorized_tool` | critical | tool not in `allowed_tools` |
| `approval_bypass` | critical | a tool in `approval_required` ran without `attributes.approved` |
| `orphan_span` | low | parent span id not found |

```bash
curl -X POST localhost:8000/api/v1/traces/$ID/analyze -H "Authorization: Bearer $KEY" \
  -d '{"policy": {"allowed_tools": ["lookup_order"], "approval_required": ["issue_refund"]}}'
```
