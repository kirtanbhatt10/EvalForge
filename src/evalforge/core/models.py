"""Public, storage-independent domain types.

These Pydantic models are what the SDK, CLI and API exchange. They never expose
SQLAlchemy rows directly.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


def utcnow() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------- datasets


class TestCase(BaseModel):
    """One evaluation case. ``input`` is free-form so any application shape fits."""

    __test__ = False  # stop pytest from collecting this class
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=200)
    input: dict[str, Any]
    expected_output: Any | None = None
    context: list[str] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    tags: list[str] = Field(default_factory=list)

    @field_validator("tags")
    @classmethod
    def _tags_are_short(cls, v: list[str]) -> list[str]:
        for tag in v:
            if not tag or len(tag) > 64:
                raise ValueError("tags must be 1-64 characters")
        return v


# --------------------------------------------------------------------------- providers


class Message(BaseModel):
    role: Literal["system", "user", "assistant", "tool"]
    content: str


class CompletionRequest(BaseModel):
    model: str
    messages: list[Message]
    temperature: float | None = None
    max_tokens: int | None = None
    top_p: float | None = None
    seed: int | None = None
    stop: list[str] | None = None
    extra: dict[str, Any] = Field(default_factory=dict)


class TokenUsage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class Completion(BaseModel):
    text: str
    usage: TokenUsage = Field(default_factory=TokenUsage)
    latency_ms: float = 0.0
    model: str | None = None
    finish_reason: str | None = None
    usage_estimated: bool = False


class ModelPricing(BaseModel):
    """USD per one million tokens. Always an estimate supplied by configuration."""

    input_per_million: float = 0.0
    output_per_million: float = 0.0
    source: str = "user-config"

    def estimate(self, usage: TokenUsage) -> float:
        return (
            usage.input_tokens * self.input_per_million
            + usage.output_tokens * self.output_per_million
        ) / 1_000_000


class ProviderSpec(BaseModel):
    """How to reach a provider. Secrets are referenced by environment variable name only."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    type: Literal["mock", "openai", "anthropic", "gemini", "ollama", "http"]
    base_url: str | None = None
    api_key_env: str | None = Field(
        default=None, description="Name of the environment variable that holds the API key"
    )
    timeout_s: float = 60.0
    options: dict[str, Any] = Field(default_factory=dict)

    @field_validator("api_key_env")
    @classmethod
    def _env_name_only(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if not v.replace("_", "").isalnum() or not (v[0].isalpha() or v[0] == "_"):
            raise ValueError(
                "api_key_env must be the NAME of an environment variable (e.g. OPENAI_API_KEY), "
                "not the key itself"
            )
        return v


class ModelConfig(BaseModel):
    """A fully specified model configuration; recorded verbatim on every experiment."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=100)
    provider: str
    model: str
    system_prompt: str | None = None
    prompt_template: str = "{{input.prompt}}"
    prompt_version: str | None = None
    temperature: float | None = 0.0
    max_tokens: int | None = 1024
    top_p: float | None = None
    seed: int | None = None
    params: dict[str, Any] = Field(default_factory=dict)
    pricing: ModelPricing | None = None


# --------------------------------------------------------------------------- evaluation


class ScoreKind(StrEnum):
    DETERMINISTIC = "deterministic"
    HEURISTIC = "heuristic"
    MODEL = "model"
    HUMAN = "human"


class MetricStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    ERROR = "error"
    NEEDS_REVIEW = "needs_review"
    SKIPPED = "skipped"


class MetricScore(BaseModel):
    name: str
    score: float | None
    status: MetricStatus
    kind: ScoreKind
    evaluator_version: str = "1"
    threshold: float | None = None
    reason: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)
    cost_usd: float = 0.0

    @property
    def passed(self) -> bool:
        return self.status == MetricStatus.PASS


class CaseStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    ERROR = "error"
    NEEDS_REVIEW = "needs_review"


class CaseResult(BaseModel):
    case_id: str
    status: CaseStatus
    input: dict[str, Any] | None = None
    expected_output: Any | None = None
    output: str | None = None
    error: str | None = None
    error_type: str | None = None
    metrics: list[MetricScore] = Field(default_factory=list)
    latency_ms: float | None = None
    usage: TokenUsage = Field(default_factory=TokenUsage)
    cost_usd: float = 0.0
    retries: int = 0
    tags: list[str] = Field(default_factory=list)

    def metric(self, name: str) -> MetricScore | None:
        return next((m for m in self.metrics if m.name == name), None)


class ExperimentStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class MetricAggregate(BaseModel):
    name: str
    kind: ScoreKind
    mean: float | None
    pass_rate: float
    count: int
    errors: int = 0


class ExperimentSummary(BaseModel):
    total_cases: int
    passed: int
    failed: int
    errored: int
    needs_review: int
    pass_rate: float
    metrics: dict[str, MetricAggregate]
    latency_p50_ms: float | None
    latency_p95_ms: float | None
    latency_mean_ms: float | None
    input_tokens: int
    output_tokens: int
    total_cost_usd: float
    judge_cost_usd: float
    cost_per_100_cases_usd: float
    retries: int
    cost_is_estimate: bool = True

    def __str__(self) -> str:
        def ms(v: float | None) -> str:
            return "n/a" if v is None else f"{v:.0f}ms"

        lines = [
            f"cases: {self.total_cases}  passed: {self.passed}  failed: {self.failed}  "
            f"errors: {self.errored}  needs_review: {self.needs_review}  "
            f"pass_rate: {self.pass_rate:.1%}",
            f"latency p50/p95: {ms(self.latency_p50_ms)}/{ms(self.latency_p95_ms)}  "
            f"tokens in/out: {self.input_tokens}/{self.output_tokens}  "
            f"est. cost: ${self.total_cost_usd:.4f}",
        ]
        for name, m in self.metrics.items():
            mean = "n/a" if m.mean is None else f"{m.mean:.3f}"
            lines.append(
                f"  {name:<24} [{m.kind.value:<13}] mean={mean}  pass={m.pass_rate:.1%}  "
                f"n={m.count}" + (f"  errors={m.errors}" if m.errors else "")
            )
        return "\n".join(lines)


class RunSettings(BaseModel):
    concurrency: int = Field(default=4, ge=1, le=64)
    timeout_s: float = Field(default=60.0, gt=0, le=900)
    max_retries: int = Field(default=2, ge=0, le=10)
    backoff_base_s: float = Field(default=0.5, ge=0)
    backoff_max_s: float = Field(default=20.0, ge=0)
    store_raw_io: bool = True


class ReproducibilityRecord(BaseModel):
    """Everything needed to re-run an experiment (best-effort for non-deterministic models)."""

    evalforge_version: str
    dataset_name: str
    dataset_version: int | None
    dataset_hash: str
    model_config_snapshot: ModelConfig
    provider_type: str
    provider_base_url: str | None
    evaluators: list[dict[str, Any]]
    run_settings: RunSettings
    reproducibility: Literal["exact", "best_effort"]
    python_version: str
    started_at: datetime
    finished_at: datetime | None = None
