"""Local-mode SDK: everything runs in-process against a SQLite (or Postgres) store.

No account, no server and no network access are required beyond the model providers
you configure yourself.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine, Iterable
from pathlib import Path
from typing import Any

from evalforge.config import Settings, get_settings
from evalforge.core.models import (
    CaseResult,
    ExperimentSummary,
    ModelConfig,
    ProviderSpec,
    RunSettings,
    TestCase,
)
from evalforge.datasets.io import dump_json, dump_jsonl, load_dataset_file, validate_cases
from evalforge.errors import ConfigurationError, NotFoundError
from evalforge.evaluators.base import Evaluator
from evalforge.regression.compare import RegressionReport, RegressionThresholds
from evalforge.regression.gates import GateResult, QualityGates, evaluate_gates
from evalforge.sdk.config import ProjectConfig
from evalforge.security.library import SecuritySuite
from evalforge.security.scanner import SecuritySummary
from evalforge.services.datasets import DatasetService, dataset_dict, version_dict
from evalforge.services.experiments import ExperimentService
from evalforge.services.projects import ProjectService, project_dict
from evalforge.services.regressions import RegressionService
from evalforge.services.reports import comparison_markdown, experiment_markdown, render
from evalforge.services.security import SecurityService
from evalforge.services.traces import TraceService
from evalforge.storage.db import Database
from evalforge.tracing.models import Trace
from evalforge.tracing.recorder import Tracer

EvaluatorLike = Evaluator | dict[str, Any] | str


def _run[T](coro: Coroutine[Any, Any, T]) -> T:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    coro.close()
    raise RuntimeError(
        "An event loop is already running (e.g. Jupyter). Use the async variant, "
        "e.g. `await forge.aevaluate(...)`."
    )


def _evaluator_specs(evaluators: Iterable[EvaluatorLike]) -> list[Evaluator | dict[str, Any]]:
    out: list[Evaluator | dict[str, Any]] = []
    for e in evaluators:
        out.append({"type": e} if isinstance(e, str) else e)
    return out


class ExperimentRun:
    """Handle to a finished (or running) experiment."""

    def __init__(self, forge: LocalEvalForge, experiment_id: str) -> None:
        self._forge = forge
        self.id = experiment_id

    def refresh(self) -> dict[str, Any]:
        return self._forge.experiments.get(self.id)

    @property
    def status(self) -> str:
        return str(self.refresh()["status"])

    def summary(self) -> ExperimentSummary:
        data = self.refresh()["summary"]
        if data is None:
            raise NotFoundError("experiment has no summary yet")
        return ExperimentSummary.model_validate(data)

    def results(self, *, status: str | None = None, limit: int = 1000) -> list[CaseResult]:
        return self._forge.experiments.results(self.id, status=status, limit=limit)[0]

    def failures(self) -> list[CaseResult]:
        return self.results(status="fail") + self.results(status="error")

    def check(self, gates: QualityGates | dict[str, Any]) -> GateResult:
        g = gates if isinstance(gates, QualityGates) else QualityGates.model_validate(gates)
        result = evaluate_gates(g, self.summary())
        self._forge.experiments.record_gate(self.id, result)
        return result

    def export(self, fmt: str = "json") -> str:
        return self._forge.export_report(self.id, fmt)

    def __repr__(self) -> str:
        return f"ExperimentRun(id={self.id!r})"


class LocalEvalForge:
    def __init__(
        self,
        project: str,
        *,
        database_url: str | None = None,
        home: str | Path | None = None,
        create: bool = True,
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        if home is not None:
            self.settings = self.settings.model_copy(update={"home": Path(home)})
        url = database_url or self.settings.resolved_database_url()
        self.db = Database(url)
        self.db.create_all()
        self.experiments = ExperimentService(self.db)
        self.security = SecurityService(self.db)
        self.traces = TraceService(self.db)
        self.regressions = RegressionService(self.db)
        with self.db.session() as s:
            ps = ProjectService(s)
            p = ps.get_or_create(project) if create else ps.get(project)
            self.project_id, self.project = p.id, p.slug

    def close(self) -> None:
        """Release database connections. Also called when used as a context manager."""
        self.db.close()

    def __enter__(self) -> LocalEvalForge:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ config

    @classmethod
    def from_config(cls, config: ProjectConfig, **kw: Any) -> LocalEvalForge:
        forge = cls(config.project, **kw)
        forge.apply_config(config)
        return forge

    def apply_config(self, config: ProjectConfig) -> None:
        """Sync providers, models and datasets from a config file (idempotent)."""
        with self.db.session() as s:
            ps = ProjectService(s)
            p = ps.get(self.project_id)
            p.name = config.name or p.name
            p.description = config.description or p.description
            p.environment = config.environment
            p.settings = {**(p.settings or {}), "pricing": config.pricing}
            for spec in config.providers:
                ps.upsert_provider(p, spec)
            for model in config.models:
                ps.upsert_model(p, model)
            dss = DatasetService(s)
            for ref in config.datasets:
                path = config.resolve_path(ref.path)
                cases = load_dataset_file(
                    path,
                    max_cases=self.settings.max_dataset_cases,
                    max_case_bytes=self.settings.max_case_bytes,
                )
                dss.upsert(
                    p,
                    ref.name,
                    cases,
                    description=ref.description,
                    kind=ref.kind,
                    note=f"synced from {ref.path}",
                )

    # ------------------------------------------------------------------ projects

    def info(self) -> dict[str, Any]:
        with self.db.session() as s:
            ps = ProjectService(s)
            p = ps.get(self.project_id)
            return {
                **project_dict(p),
                "models": [m.name for m in ps.models(p)],
                "providers": [x.name for x in ps.providers(p)],
            }

    def add_provider(self, name: str, type: str, **kw: Any) -> None:
        spec = ProviderSpec(name=name, type=type, **kw)
        with self.db.session() as s:
            ps = ProjectService(s)
            ps.upsert_provider(ps.get(self.project_id), spec)

    def add_model(self, name: str, provider: str, model: str, **kw: Any) -> ModelConfig:
        cfg = ModelConfig(name=name, provider=provider, model=model, **kw)
        with self.db.session() as s:
            ps = ProjectService(s)
            ps.upsert_model(ps.get(self.project_id), cfg)
        return cfg

    def models(self) -> list[ModelConfig]:
        with self.db.session() as s:
            ps = ProjectService(s)
            return ps.models(ps.get(self.project_id))

    # ------------------------------------------------------------------ datasets

    def create_dataset(
        self,
        name: str,
        cases: Iterable[TestCase | dict[str, Any]] | None = None,
        *,
        path: str | Path | None = None,
        description: str = "",
        kind: str = "general",
    ) -> dict[str, Any]:
        """Create a dataset, or add a new version if it already exists."""
        if path is not None:
            parsed = load_dataset_file(
                path,
                max_cases=self.settings.max_dataset_cases,
                max_case_bytes=self.settings.max_case_bytes,
            )
        elif cases is not None:
            parsed = validate_cases(
                [c.model_dump() if isinstance(c, TestCase) else c for c in cases],
                max_cases=self.settings.max_dataset_cases,
                max_case_bytes=self.settings.max_case_bytes,
            )
        else:
            raise ConfigurationError("pass either cases=... or path=...")
        with self.db.session() as s:
            ps = ProjectService(s)
            ds = DatasetService(s).upsert(
                ps.get(self.project_id), name, parsed, description=description, kind=kind
            )
            return dataset_dict(ds)

    def datasets(self) -> list[dict[str, Any]]:
        with self.db.session() as s:
            ps = ProjectService(s)
            return [dataset_dict(d) for d in DatasetService(s).list(ps.get(self.project_id))]

    def dataset_versions(self, name: str) -> list[dict[str, Any]]:
        with self.db.session() as s:
            ds = DatasetService(s).get(ProjectService(s).get(self.project_id), name)
            return [version_dict(v) for v in ds.versions]

    def dataset_cases(self, name: str, version: int | None = None) -> list[TestCase]:
        with self.db.session() as s:
            dss = DatasetService(s)
            ds = dss.get(ProjectService(s).get(self.project_id), name)
            return list(dss.iter_cases(dss.version(ds, version)))

    def export_dataset(self, name: str, fmt: str = "jsonl", version: int | None = None) -> str:
        cases = self.dataset_cases(name, version)
        return dump_jsonl(cases) if fmt == "jsonl" else dump_json(cases)

    # ------------------------------------------------------------------ evaluation

    async def aevaluate(
        self,
        dataset: str,
        model: str | ModelConfig,
        evaluators: Iterable[EvaluatorLike],
        *,
        judge: str | None = None,
        settings: RunSettings | dict[str, Any] | None = None,
        name: str | None = None,
        dataset_version: int | None = None,
        case_ids: list[str] | None = None,
        group_id: str | None = None,
        kind: str = "evaluation",
        allow_custom_code: bool = False,
        base_dir: Path | None = None,
        on_progress: Any = None,
    ) -> ExperimentRun:
        run_settings = (
            settings
            if isinstance(settings, RunSettings)
            else RunSettings.model_validate(settings or {})
        )
        override = model if isinstance(model, ModelConfig) else None
        if override is not None:
            self.add_model(
                override.name,
                override.provider,
                override.model,
                **override.model_dump(exclude={"name", "provider", "model"}),
            )
        exp_id = self.experiments.prepare(
            self.project_id,
            dataset,
            override.name if override else str(model),
            _evaluator_specs(evaluators),
            dataset_version=dataset_version,
            settings=run_settings,
            judge_model=judge,
            name=name,
            case_ids=case_ids,
            group_id=group_id,
            kind=kind,
            allow_custom_code=allow_custom_code,
            base_dir=base_dir,
        )
        await self.experiments.execute(exp_id, on_progress=on_progress)
        return ExperimentRun(self, exp_id)

    def evaluate(
        self, dataset: str, model: str | ModelConfig, evaluators: Iterable[EvaluatorLike], **kw: Any
    ) -> ExperimentRun:
        return _run(self.aevaluate(dataset, model, evaluators, **kw))

    async def aarena(
        self, dataset: str, models: list[str], evaluators: Iterable[EvaluatorLike], **kw: Any
    ) -> list[ExperimentRun]:
        """Run the identical dataset version and evaluators against several models."""
        import uuid

        evs = list(evaluators)
        group = uuid.uuid4().hex
        with self.db.session() as s:
            dss = DatasetService(s)
            pinned = dss.get(ProjectService(s).get(self.project_id), dataset).latest_version
        kw.setdefault("dataset_version", pinned)
        runs = []
        for m in models:
            runs.append(await self.aevaluate(dataset, m, evs, group_id=group, **kw))
        return runs

    def arena(
        self, dataset: str, models: list[str], evaluators: Iterable[EvaluatorLike], **kw: Any
    ) -> list[ExperimentRun]:
        return _run(self.aarena(dataset, models, evaluators, **kw))

    def experiment(self, ref: str = "latest") -> ExperimentRun:
        return ExperimentRun(self, self.experiments.resolve_ref(self.project_id, ref))

    def compare(
        self,
        baseline: str = "previous",
        candidate: str = "latest",
        thresholds: RegressionThresholds | dict[str, Any] | None = None,
    ) -> RegressionReport:
        cand = self.experiments.resolve_ref(self.project_id, candidate)
        base = self.experiments.resolve_ref(self.project_id, baseline, exclude=cand)
        th = (
            thresholds
            if isinstance(thresholds, RegressionThresholds) or thresholds is None
            else RegressionThresholds.model_validate(thresholds)
        )
        return self.experiments.compare(base, cand, th)

    # ------------------------------------------------------------------ security

    async def asecurity_scan(
        self,
        model: str,
        suites: list[str] | None = None,
        *,
        authorized: bool = False,
        actor: str = "sdk",
        custom_suites: list[SecuritySuite] | None = None,
        concurrency: int = 2,
    ) -> tuple[str, SecuritySummary]:
        from evalforge.errors import SecurityScanNotAuthorizedError

        if not authorized:
            raise SecurityScanNotAuthorizedError(
                "Pass authorized=True to confirm you own or may test this target."
            )
        scan_id = self.security.prepare(
            self.project_id, model, suites, authorized_by=actor, custom_suites=custom_suites
        )
        return scan_id, await self.security.execute(scan_id, concurrency=concurrency)

    def security_scan(
        self, model: str, suites: list[str] | None = None, **kw: Any
    ) -> tuple[str, SecuritySummary]:
        return _run(self.asecurity_scan(model, suites, **kw))

    # ------------------------------------------------------------------ regression

    def save_regressions(
        self,
        experiment: str = "latest",
        *,
        case_ids: list[str] | None = None,
        suite: str = "default",
        baseline: str | None = None,
        reason: str = "",
    ) -> list[dict[str, Any]]:
        exp_id = self.experiments.resolve_ref(self.project_id, experiment)
        base_id = (
            self.experiments.resolve_ref(self.project_id, baseline, exclude=exp_id)
            if baseline
            else None
        )
        return self.regressions.save_from_experiment(
            exp_id, case_ids=case_ids, suite=suite, baseline_experiment_id=base_id, reason=reason
        )

    async def arun_regression_suite(
        self,
        model: str,
        suite: str = "default",
        evaluators: Iterable[EvaluatorLike] = ("not_empty",),
        **kw: Any,
    ) -> ExperimentRun:
        ds = self.regressions.dataset_for_suite(self.project_id, suite)
        return await self.aevaluate(
            ds,
            model,
            evaluators,
            kind="regression",
            name=kw.pop("name", f"regression suite '{suite}' on {model}"),
            **kw,
        )

    def run_regression_suite(
        self,
        model: str,
        suite: str = "default",
        evaluators: Iterable[EvaluatorLike] = ("not_empty",),
        **kw: Any,
    ) -> ExperimentRun:
        return _run(self.arun_regression_suite(model, suite, evaluators, **kw))

    # ------------------------------------------------------------------ tracing / reports

    def tracer(self) -> Tracer:
        """A tracer whose completed traces are stored in this project."""

        def store(trace: Trace) -> None:
            self.traces.ingest(self.project_id, trace)

        return Tracer(sink=store)

    def export_report(self, experiment: str, fmt: str = "markdown") -> str:
        exp_id = self.experiments.resolve_ref(self.project_id, experiment)
        exp = self.experiments.get(exp_id)
        failures = [
            r.model_dump(mode="json")
            for r in self.experiments.results(exp_id, status="fail", limit=500)[0]
        ]
        md = experiment_markdown(exp, failures)
        return render({**exp, "failures": failures}, md, fmt, exp["name"])  # type: ignore[arg-type]

    def export_comparison(self, report: RegressionReport, fmt: str = "markdown") -> str:
        return render(
            report.model_dump(mode="json"),
            comparison_markdown(report),
            fmt,  # type: ignore[arg-type]
            "EvalForge regression report",
        )
