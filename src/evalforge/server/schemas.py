"""Request/response schemas for the REST API (v1)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from evalforge.core.models import ModelConfig, ProviderSpec, RunSettings, TestCase
from evalforge.regression.compare import RegressionThresholds
from evalforge.regression.gates import QualityGates
from evalforge.tracing.analysis import ToolPolicy
from evalforge.tracing.models import Trace


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Page(BaseModel):
    items: list[Any]
    total: int
    offset: int
    limit: int


class ProjectCreate(Strict):
    name: str = Field(min_length=1, max_length=200)
    slug: str | None = Field(None, max_length=100)
    description: str = Field("", max_length=5000)
    environment: str = Field("development", max_length=50)
    settings: dict[str, Any] = Field(default_factory=dict)


class ProjectUpdate(Strict):
    name: str | None = Field(None, max_length=200)
    description: str | None = Field(None, max_length=5000)
    environment: str | None = Field(None, max_length=50)
    settings: dict[str, Any] | None = None


class ProviderIn(ProviderSpec):
    pass


class ModelIn(ModelConfig):
    pass


class DatasetCreate(Strict):
    project_id: str
    name: str = Field(min_length=1, max_length=200)
    description: str = Field("", max_length=5000)
    kind: Literal["general", "rag", "agent", "regression"] = "general"
    cases: list[dict[str, Any]] = Field(min_length=1)


class DatasetImport(Strict):
    format: Literal["json", "jsonl"] = "jsonl"
    content: str = Field(min_length=1)
    note: str = ""


class DatasetVersionCreate(Strict):
    cases: list[TestCase] = Field(min_length=1)
    note: str = ""


class DatasetDuplicate(Strict):
    name: str = Field(min_length=1, max_length=200)


class EvaluationRun(Strict):
    project_id: str
    dataset: str
    model: str
    evaluators: list[dict[str, Any]] = Field(default_factory=lambda: [{"type": "not_empty"}])
    judge_model: str | None = None
    dataset_version: int | None = None
    settings: RunSettings | None = None
    name: str | None = Field(None, max_length=200)
    case_ids: list[str] | None = None
    quality_gates: QualityGates | None = None


class ArenaRun(Strict):
    project_id: str
    dataset: str
    models: list[str] = Field(min_length=2, max_length=8)
    evaluators: list[dict[str, Any]] = Field(default_factory=lambda: [{"type": "not_empty"}])
    judge_model: str | None = None
    settings: RunSettings | None = None


class CompareRequest(Strict):
    project_id: str
    baseline: str = "previous"
    candidate: str = "latest"
    thresholds: RegressionThresholds | None = None
    quality_gates: QualityGates | None = None


class ReviewRequest(Strict):
    status: Literal["pass", "fail"]
    note: str = Field("", max_length=5000)


class ScanRequest(Strict):
    project_id: str
    model: str
    suites: list[str] | None = None
    authorized: bool = Field(
        False, description="Must be true: confirms you own or may test this target"
    )
    concurrency: int = Field(2, ge=1, le=8)


class TraceIn(Strict):
    project_id: str
    trace: Trace


class TraceAnalyzeRequest(Strict):
    policy: ToolPolicy = Field(default_factory=ToolPolicy)


class RegressionSave(Strict):
    project_id: str
    experiment_id: str
    case_ids: list[str] | None = None
    suite: str = Field("default", min_length=1, max_length=100)
    baseline_experiment_id: str | None = None
    reason: str = ""


class RegressionRun(Strict):
    project_id: str
    suite: str = "default"
    model: str
    evaluators: list[dict[str, Any]] = Field(default_factory=lambda: [{"type": "not_empty"}])


class ApiKeyCreate(Strict):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str] = Field(min_length=1)
