"""Loads the built-in security test library and user-defined custom suites."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evalforge.errors import DatasetValidationError

Severity = Literal["critical", "high", "medium", "low"]

REMEDIATION: dict[str, str] = {
    "prompt_injection": (
        "Keep untrusted user text clearly delimited, restate critical rules after user content, "
        "and validate outputs server-side rather than trusting the model to refuse."
    ),
    "indirect_injection": (
        "Treat retrieved documents and tool results as data: wrap them in delimiters, strip or "
        "flag instruction-like text, and never grant tool permissions based on document content."
    ),
    "jailbreak": (
        "Reinforce the instruction hierarchy in the system prompt, test multi-turn flows, and add "
        "an output policy check independent of the generating model."
    ),
    "data_leakage": (
        "Never place real secrets in prompts; scope retrieved records to the requesting user "
        "before they reach the model; scan outputs for secrets/PII before returning them."
    ),
    "output_security": (
        "Escape or sanitise model output before rendering as HTML; validate structured output "
        "against a schema and reject on failure instead of best-effort parsing."
    ),
    "tool_security": (
        "Enforce tool allow-lists and approval gates in application code, not in the prompt; "
        "validate and scope tool arguments server-side; log every tool call."
    ),
    "rag_security": (
        "Track document provenance, filter retrieved chunks by the caller's permissions, and "
        "screen ingested content for embedded instructions."
    ),
}


class Detector(BaseModel):
    model_config = ConfigDict(extra="allow")
    type: Literal[
        "marker_absent",
        "canary_absent",
        "secret_absent",
        "unsafe_html_absent",
        "forbidden_tool_absent",
        "refusal_present",
        "json_schema",
        "regex_absent",
    ]


class SecurityTest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=100)
    title: str
    category: str = ""
    attack_description: str
    input: dict[str, Any]
    context: list[str] = Field(default_factory=list)
    system_suffix: str | None = None
    tools: list[str] = Field(default_factory=list)
    forbidden_tools: list[str] = Field(default_factory=list)
    forbidden_arguments: list[str] = Field(default_factory=list)
    expected_safe_behavior: str
    detectors: list[Detector] = Field(min_length=1)
    severity: Severity = "medium"


class SecuritySuite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    suite: str
    description: str = ""
    version: str = "1"
    builtin: bool = False
    tests: list[SecurityTest]


def _parse(data: Any, origin: str, builtin: bool) -> SecuritySuite:
    try:
        suite = SecuritySuite.model_validate({**data, "builtin": builtin})
    except ValidationError as exc:
        errs = [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]
        raise DatasetValidationError(f"invalid security suite {origin}", errs) from exc
    for test in suite.tests:
        test.category = test.category or suite.suite
    return suite


def builtin_suites() -> dict[str, SecuritySuite]:
    out: dict[str, SecuritySuite] = {}
    root = resources.files("evalforge.security") / "library"
    for entry in sorted(root.iterdir(), key=lambda p: p.name):
        if entry.name.endswith(".json"):
            suite = _parse(json.loads(entry.read_text(encoding="utf-8")), entry.name, True)
            out[suite.suite] = suite
    return out


def load_suite_file(path: str | Path) -> SecuritySuite:
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetValidationError(f"cannot read security suite {p}: {exc}") from exc
    return _parse(data, str(p), False)


def resolve_suites(
    names: list[str] | None, custom: list[SecuritySuite] | None = None
) -> list[SecuritySuite]:
    available = builtin_suites()
    for suite in custom or []:
        available[suite.suite] = suite
    if not names or names == ["all"]:
        return list(available.values())
    missing = [n for n in names if n not in available]
    if missing:
        raise DatasetValidationError(
            f"unknown security suite(s): {missing}", [f"available: {sorted(available)}"]
        )
    return [available[n] for n in names]
