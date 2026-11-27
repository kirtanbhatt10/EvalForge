"""Build evaluators from declarative specs (YAML/JSON/API).

Spec shape: ``{"type": "<type_name>", "name": "...", "threshold": 0.8, ...params}``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from evalforge.errors import ConfigurationError
from evalforge.evaluators.base import Evaluator
from evalforge.evaluators.custom import SandboxedEvaluator
from evalforge.evaluators.deterministic import (
    Contains,
    ExactMatch,
    JSONSchemaValid,
    LengthConstraint,
    NotEmpty,
    OutputFormat,
    RegexMatch,
    RequiredKeywords,
)
from evalforge.evaluators.judge import JudgeEvaluator
from evalforge.evaluators.rag import (
    ContextPrecision,
    ContextRecall,
    ContextRelevance,
    Faithfulness,
    RetrievalQuality,
)
from evalforge.evaluators.semantic import (
    AnswerCorrectness,
    AnswerRelevance,
    HallucinationIndicator,
    InstructionFollowing,
    SemanticSimilarity,
)

EVALUATORS: dict[str, type[Evaluator]] = {
    cls.type_name: cls
    for cls in [
        ExactMatch,
        Contains,
        RegexMatch,
        JSONSchemaValid,
        RequiredKeywords,
        LengthConstraint,
        NotEmpty,
        OutputFormat,
        SemanticSimilarity,
        AnswerCorrectness,
        AnswerRelevance,
        HallucinationIndicator,
        InstructionFollowing,
        Faithfulness,
        ContextRelevance,
        ContextPrecision,
        ContextRecall,
        RetrievalQuality,
        JudgeEvaluator,
    ]
}


def available_evaluators() -> dict[str, dict[str, str]]:
    return {
        name: {
            "kind": cls.kind.value,
            "version": cls.version,
            "doc": (cls.__doc__ or "").strip().splitlines()[0] if cls.__doc__ else "",
        }
        for name, cls in sorted(EVALUATORS.items())
    }


def build_evaluator(
    spec: dict[str, Any], *, allow_custom_code: bool = False, base_dir: Path | None = None
) -> Evaluator:
    if not isinstance(spec, dict) or "type" not in spec:
        raise ConfigurationError(f"evaluator spec needs a 'type': {spec!r}")
    params = {k: v for k, v in spec.items() if k not in {"type", "version", "kind"}}
    type_name = spec["type"]
    if type_name == "custom":
        target = params.pop("target", None)
        if not target:
            raise ConfigurationError("custom evaluator requires 'target: file.py:function'")
        return SandboxedEvaluator(
            target, allow_custom_code=allow_custom_code, base_dir=base_dir, **params
        )
    cls = EVALUATORS.get(type_name)
    if cls is None:
        raise ConfigurationError(
            f"unknown evaluator '{type_name}'. Available: {', '.join(sorted(EVALUATORS))}, custom"
        )
    if "scale" in params and isinstance(params["scale"], list):
        params["scale"] = tuple(params["scale"])
    try:
        return cls(**params)
    except TypeError as exc:
        raise ConfigurationError(f"bad parameters for evaluator '{type_name}': {exc}") from exc


def build_evaluators(specs: list[dict[str, Any]], **kw: Any) -> list[Evaluator]:
    evaluators = [build_evaluator(s, **kw) for s in specs]
    names = [e.name for e in evaluators]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        raise ConfigurationError(
            f"duplicate evaluator names {sorted(dupes)}; set 'name' to disambiguate"
        )
    return evaluators
