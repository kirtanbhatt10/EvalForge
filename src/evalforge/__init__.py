"""EvalForge — test your AI, trust your results.

Quick start (local mode, no API keys)::

    from evalforge import EvalForge
    from evalforge.metrics import ExactMatch

    forge = EvalForge(project="my-ai-app")
    forge.add_provider("mock", "mock", options={"default": "Paris"})
    forge.add_model("baseline", provider="mock", model="mock-1")
    forge.create_dataset("geo", [{"input": "Capital of France?", "expected_output": "Paris"}])
    print(forge.evaluate("geo", "baseline", [ExactMatch()]).summary())
"""

from evalforge.core.models import ModelConfig, ProviderSpec, RunSettings, TestCase
from evalforge.errors import EvalForgeError
from evalforge.regression.compare import RegressionThresholds
from evalforge.regression.gates import QualityGates
from evalforge.sdk.client import EvalForge
from evalforge.sdk.local import ExperimentRun, LocalEvalForge
from evalforge.tracing.recorder import Tracer
from evalforge.version import __version__

__all__ = [
    "EvalForge",
    "EvalForgeError",
    "ExperimentRun",
    "LocalEvalForge",
    "ModelConfig",
    "ProviderSpec",
    "QualityGates",
    "RegressionThresholds",
    "RunSettings",
    "TestCase",
    "Tracer",
    "__version__",
]
