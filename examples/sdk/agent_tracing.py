"""Record an agent run with the EvalForge tracer and analyse it.

    python examples/sdk/agent_tracing.py
"""

from evalforge import EvalForge
from evalforge.tracing.analysis import ToolPolicy, analyze_trace

forge = EvalForge(project="tracing-example")
tracer = forge.tracer()  # traces are stored in the project and shown in the Agent Inspector


def lookup_order(order_id: str) -> dict:
    if order_id != "1042":
        raise LookupError(f"order {order_id} not found")
    return {"status": "shipped"}


with tracer.trace("support-agent", input="Where is order 1042?") as t:
    with t.llm("plan", model="my-model", input_tokens=120, output_tokens=18) as span:
        span.output = '{"tool": "lookup_order", "arguments": {"order_id": "1042"}}'
    with t.tool("lookup_order", args={"order_id": "1042"}) as span:
        span.tool_result = lookup_order("1042")
    with t.tool("issue_refund", args={"amount": 20}) as span:  # no approval recorded
        span.tool_result = {"ok": True}

analysis = analyze_trace(tracer.traces[-1], ToolPolicy(approval_required=["issue_refund"]))
print("tool sequence:", analysis.tool_sequence)
for issue in analysis.issues:
    print(f"[{issue.severity}] {issue.type}: {issue.message}")
