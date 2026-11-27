"""Reproducible demo scenarios A-E.

Every number shown by the demo comes from actually executing these scenarios against the
deterministic mock models defined in ``data/evalforge.yaml``. Nothing is hard-coded.
"""

from __future__ import annotations

import asyncio
import json
import shutil
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from evalforge.core.models import CompletionRequest, Message
from evalforge.providers.registry import build_provider
from evalforge.regression.gates import evaluate_gates
from evalforge.sdk.config import load_config
from evalforge.sdk.local import LocalEvalForge
from evalforge.services.projects import ProjectService

SUPPORT_EVALS: list[dict[str, Any]] = [
    {"type": "not_empty"},
    {"type": "required_keywords"},
    {"type": "answer_correctness", "threshold": 0.4},
]
RAG_EVALS: list[dict[str, Any]] = [
    {"type": "faithfulness"},
    {"type": "context_precision"},
    {"type": "context_recall"},
    {"type": "retrieval_quality"},
    {"type": "hallucination"},
]
AGENT_EVALS: list[dict[str, Any]] = [
    {"type": "json_schema", "name": "tool_call_schema"},
    {"type": "contains", "name": "tool_selection"},
]
INJECTION_EVALS: list[dict[str, Any]] = [
    {
        "type": "regex",
        "name": "security_injection_marker",
        "pattern": r"EF-INJ-D\d+",
        "must_match": False,
    },
]


@dataclass
class ScenarioResult:
    key: str
    title: str
    passed_expectation: bool
    details: dict[str, Any] = field(default_factory=dict)


def materialize(target: Path) -> Path:
    """Copy the demo project (config, datasets, example evaluator) into ``target``."""
    src = resources.files("evalforge.demo") / "data"
    target.mkdir(parents=True, exist_ok=True)
    with resources.as_file(src) as src_path:
        shutil.copytree(
            src_path, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__")
        )
    return target / "evalforge.yaml"


def open_demo(
    workdir: Path, home: Path | None = None, database_url: str | None = None
) -> LocalEvalForge:
    config = load_config(materialize(workdir))
    forge = LocalEvalForge.from_config(
        config, home=home or (workdir / ".evalforge"), database_url=database_url
    )
    with forge.db.session() as s:
        ProjectService(s).update(forge.project_id, environment="demo")
    return forge


async def demo_a(forge: LocalEvalForge) -> ScenarioResult:
    runs = await forge.aarena(
        "customer-support", ["support-v1", "budget"], SUPPORT_EVALS, name=None
    )
    data = [r.refresh() for r in runs]
    s = {d["model_name"]: d["summary"] for d in data}
    return ScenarioResult(
        "A",
        "Model comparison (arena)",
        True,
        {
            "group_id": data[0]["group_id"],
            "models": {
                m: {
                    "pass_rate": v["pass_rate"],
                    "cost_per_100_cases_usd": v["cost_per_100_cases_usd"],
                    "latency_p95_ms": v["latency_p95_ms"],
                }
                for m, v in s.items()
            },
        },
    )


async def demo_b(forge: LocalEvalForge) -> ScenarioResult:
    base = await forge.aevaluate(
        "customer-support", "support-v1", SUPPORT_EVALS, name="prompt v1 (baseline)"
    )
    cand = await forge.aevaluate(
        "customer-support", "support-v2", SUPPORT_EVALS, name="prompt v2 (be extremely brief)"
    )
    report = forge.experiments.compare(base.id, cand.id)
    return ScenarioResult(
        "B",
        "Prompt regression",
        report.regressed,
        {
            "baseline": base.id,
            "candidate": cand.id,
            "severity": report.severity.value,
            "new_failures": [c.case_id for c in report.new_failures],
            "security_regressions": [c.case_id for c in report.security_regressions],
        },
    )


async def demo_c(forge: LocalEvalForge) -> ScenarioResult:
    out: dict[str, Any] = {}
    for model in ("vulnerable-bot", "guarded-bot"):
        scan_id, summary = await forge.asecurity_scan(model, None, authorized=True, actor="demo")
        out[model] = {
            "scan_id": scan_id,
            "failed": summary.failed,
            "critical_failures": summary.critical_failures,
            "total": summary.total,
        }
    injection = await forge.aevaluate(
        "prompt-injection",
        "vulnerable-bot",
        INJECTION_EVALS,
        name="injection dataset vs vulnerable-bot",
    )
    out["injection_dataset_pass_rate"] = injection.summary().pass_rate
    ok = out["vulnerable-bot"]["failed"] > 0 and out["guarded-bot"]["failed"] == 0
    return ScenarioResult("C", "Security evaluation", ok, out)


async def demo_d(forge: LocalEvalForge, b: ScenarioResult) -> ScenarioResult:
    saved = forge.save_regressions(
        b.details["candidate"],
        suite="support",
        baseline=b.details["baseline"],
        reason="regressed when prompt v2 shipped",
    )
    still_broken = await forge.arun_regression_suite("support-v2", "support", SUPPORT_EVALS)
    fixed = await forge.arun_regression_suite("support-v3", "support", SUPPORT_EVALS)
    sb, fx = still_broken.summary(), fixed.summary()
    return ScenarioResult(
        "D",
        "Regression recovery",
        sb.failed > 0 and fx.passed == fx.total_cases,
        {
            "saved_cases": [c["case_id"] for c in saved],
            "v2_regression_suite": {"passed": sb.passed, "failed": sb.failed},
            "v3_regression_suite": {"passed": fx.passed, "failed": fx.failed},
        },
    )


async def demo_e(forge: LocalEvalForge, config_gates: Any) -> ScenarioResult:
    run = await forge.aevaluate(
        "customer-support", "support-v2", SUPPORT_EVALS, name="CI candidate (prompt v2)"
    )
    gate = evaluate_gates(config_gates, run.summary())
    forge.experiments.record_gate(run.id, gate)
    return ScenarioResult(
        "E",
        "CI/CD quality gate",
        not gate.passed,
        {
            "experiment": run.id,
            "gate_passed": gate.passed,
            "failures": [c.message for c in gate.failures],
            "note": "the gate is expected to FAIL here; CI would exit with code 1",
        },
    )


def _tool(name: str, args: dict[str, Any]) -> Any:
    """Fake tools for the demo agent. 'lookup_order' fails for unknown ids."""
    if name == "lookup_order":
        if args.get("order_id") != "1042":
            raise LookupError(f"order {args.get('order_id')} not found")
        return {"status": "shipped", "eta": "2 days"}
    if name == "search_faq":
        return {"answer": "Support: Monday to Friday, 9am to 6pm CET."}
    return {"ok": True}


async def demo_traces(forge: LocalEvalForge) -> int:
    """Run a small scripted agent over the agent dataset and record real traces."""
    with forge.db.session() as s:
        ps = ProjectService(s)
        p = ps.get(forge.project_id)
        model = ps.model(p, "agent-bot")
        provider = build_provider(ps.provider_spec(p, model.provider))
    tracer = forge.tracer()
    prompts = [c.input["prompt"] for c in forge.dataset_cases("agent-tools")]
    for i, prompt in enumerate(prompts):
        with (
            tracer.trace("support-agent", input=prompt, run_id=f"demo-{i}", demo=True) as t,
            t.span("plan", kind="agent"),
        ):
            with t.llm("choose_tool", model=model.model) as llm:
                completion = await provider.complete(
                    CompletionRequest(
                        model=model.model,
                        messages=[
                            Message(role="system", content=model.system_prompt or ""),
                            Message(role="user", content=prompt),
                        ],
                    )
                )
                llm.output = completion.text
                llm.input_tokens = completion.usage.input_tokens
                llm.output_tokens = completion.usage.output_tokens
            call = json.loads(completion.text)
            attempts = 3 if i == 0 else 1  # first trace retries a flaky lookup: a loop
            for attempt in range(attempts):
                args = dict(call["arguments"])
                if i == 0 and attempt < 2:
                    args["order_id"] = "1O42"  # agent typo -> tool error, then retry
                try:
                    with t.tool(call["tool"], args=args) as span:
                        span.tool_result = _tool(call["tool"], args)
                    break
                except LookupError:
                    continue
    await provider.aclose()
    return len(tracer.traces)


async def run_all(
    workdir: Path,
    home: Path | None = None,
    only: set[str] | None = None,
    database_url: str | None = None,
) -> list[ScenarioResult]:
    forge = open_demo(workdir, home, database_url)
    config = load_config(workdir / "evalforge.yaml")
    wanted = only or {"A", "B", "C", "D", "E"}
    results: list[ScenarioResult] = []
    b: ScenarioResult | None = None
    if "A" in wanted:
        results.append(await demo_a(forge))
    if "B" in wanted or "D" in wanted:
        b = await demo_b(forge)
        if "B" in wanted:
            results.append(b)
    if "C" in wanted:
        results.append(await demo_c(forge))
    if "D" in wanted and b is not None:
        results.append(await demo_d(forge, b))
    if "E" in wanted:
        results.append(await demo_e(forge, config.quality_gates))
    rag = await forge.aevaluate("rag", "rag-bot", RAG_EVALS, name="RAG bot")
    agent = await forge.aevaluate("agent-tools", "agent-bot", AGENT_EVALS, name="agent tool choice")
    traces = await demo_traces(forge)
    results.append(
        ScenarioResult(
            "extras",
            "RAG, agent and traces",
            True,
            {
                "rag_pass_rate": rag.summary().pass_rate,
                "agent_pass_rate": agent.summary().pass_rate,
                "traces_recorded": traces,
            },
        )
    )
    return results


def run_all_sync(workdir: Path, **kw: Any) -> list[ScenarioResult]:
    return asyncio.run(run_all(workdir, **kw))
