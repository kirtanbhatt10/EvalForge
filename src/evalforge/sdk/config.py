"""``evalforge.yaml`` project configuration: one file describes providers, models,
datasets, evaluators, gates and security settings, and can be synced into the store.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evalforge.core.models import ModelConfig, ProviderSpec, RunSettings
from evalforge.errors import ConfigurationError
from evalforge.regression.compare import RegressionThresholds
from evalforge.regression.gates import QualityGates

DEFAULT_CONFIG_NAME = "evalforge.yaml"


class DatasetRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    path: str
    description: str = ""
    kind: str = "general"


class SecurityConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str | None = None
    suites: list[str] = Field(default_factory=lambda: ["all"])
    custom_suites: list[str] = Field(default_factory=list)
    concurrency: int = Field(2, ge=1, le=8)


class ProjectConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    project: str = Field(min_length=1)
    name: str | None = None
    description: str = ""
    environment: str = "development"
    providers: list[ProviderSpec] = Field(default_factory=list)
    models: list[ModelConfig] = Field(default_factory=list)
    datasets: list[DatasetRef] = Field(default_factory=list)
    default_model: str | None = None
    judge_model: str | None = None
    evaluators: list[dict[str, Any]] = Field(default_factory=lambda: [{"type": "not_empty"}])
    run: RunSettings = Field(default_factory=RunSettings)
    quality_gates: QualityGates | None = None
    regression: RegressionThresholds = Field(default_factory=RegressionThresholds)
    security: SecurityConfig = Field(default_factory=SecurityConfig)
    pricing: dict[str, dict[str, float]] = Field(default_factory=dict)

    # Filled by the loader; not part of the file.
    base_dir: Path = Field(default=Path("."), exclude=True)

    def dataset(self, name: str) -> DatasetRef | None:
        return next((d for d in self.datasets if d.name == name), None)

    def resolve_path(self, path: str) -> Path:
        p = Path(path)
        return p if p.is_absolute() else (self.base_dir / p)


def find_config(start: Path | None = None) -> Path | None:
    cur = (start or Path.cwd()).resolve()
    for directory in [cur, *cur.parents]:
        candidate = directory / DEFAULT_CONFIG_NAME
        if candidate.is_file():
            return candidate
    return None


def load_config(path: str | Path | None = None) -> ProjectConfig:
    p = Path(path) if path else find_config()
    if p is None or not p.is_file():
        raise ConfigurationError(
            f"No {DEFAULT_CONFIG_NAME} found. Run `evalforge init` to create one."
        )
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigurationError(f"{p}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigurationError(f"{p}: top level must be a mapping")
    try:
        cfg = ProjectConfig.model_validate(raw)
    except ValidationError as exc:
        details = "; ".join(
            f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()[:10]
        )
        raise ConfigurationError(f"{p}: {details}") from exc
    cfg.base_dir = p.parent.resolve()
    names = {pr.name for pr in cfg.providers}
    for m in cfg.models:
        if m.provider not in names:
            raise ConfigurationError(f"{p}: model '{m.name}' uses unknown provider '{m.provider}'")
    return cfg


TEMPLATE = """\
# EvalForge project configuration. Docs: docs/quickstart.md
project: {slug}
name: {name}
description: Evaluation suite for {name}

providers:
  # Deterministic mock provider: works offline with no API keys. Replace or add real ones.
  - name: mock
    type: mock
    options:
      rules:
        - match: "what is an api"
          response: "An API (Application Programming Interface) lets two programs communicate."
        - match: "capital of france"
          response: "Paris"
      default: "I'm not sure."
  # - name: openai
  #   type: openai
  #   api_key_env: OPENAI_API_KEY      # the NAME of the env var, never the key itself
  # - name: local
  #   type: ollama
  #   base_url: http://localhost:11434

models:
  - name: baseline
    provider: mock
    model: mock-v1
    system_prompt: "You are a concise, accurate assistant."
    temperature: 0

default_model: baseline

datasets:
  - name: example
    path: datasets/example.jsonl

evaluators:
  - type: not_empty
  - type: contains
  - type: answer_correctness
    threshold: 0.5

run:
  concurrency: 4
  timeout_s: 60
  max_retries: 2

# Thresholds are yours to choose; these are examples, not recommendations.
quality_gates:
  minimum_pass_rate: 0.8
  block_on_critical_security_failure: true

security:
  model: baseline
  suites: [all]
"""

EXAMPLE_DATASET = (
    '{"id": "api_basics", "input": {"prompt": "What is an API?"}, '
    '"expected_output": "An API (Application Programming Interface) lets two programs '
    'communicate.", "tags": ["basics"]}\n'
    '{"id": "capital", "input": {"prompt": "What is the capital of France?"}, '
    '"expected_output": "Paris", "tags": ["geo"]}\n'
)
