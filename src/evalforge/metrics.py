"""Public evaluator classes: ``from evalforge.metrics import ExactMatch, AnswerRelevance``."""

from evalforge.evaluators.base import EvalContext, Evaluator
from evalforge.evaluators.custom import PythonEvaluator, evaluator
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

__all__ = [
    "AnswerCorrectness",
    "AnswerRelevance",
    "Contains",
    "ContextPrecision",
    "ContextRecall",
    "ContextRelevance",
    "EvalContext",
    "Evaluator",
    "ExactMatch",
    "Faithfulness",
    "HallucinationIndicator",
    "InstructionFollowing",
    "JSONSchemaValid",
    "JudgeEvaluator",
    "LengthConstraint",
    "NotEmpty",
    "OutputFormat",
    "PythonEvaluator",
    "RegexMatch",
    "RequiredKeywords",
    "RetrievalQuality",
    "SemanticSimilarity",
    "evaluator",
]
