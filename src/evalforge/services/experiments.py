"""Experiment lifecycle: prepare -> execute (persist incrementally) -> compare/review."""

from __future__ import annotations

import builtins
import platform
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session, selectinload

from evalforge.core.models import (
    CaseResult,
    CaseStatus,
    ExperimentStatus,
    ExperimentSummary,
    MetricScore,
    MetricStatus,
    ModelConfig,
    ReproducibilityRecord,
    RunSettings,
    ScoreKind,
    TokenUsage,
)
from evalforge.engine.aggregate import SummaryBuilder
from evalforge.engine.runner import ExperimentRunner
from evalforge.errors import ConflictError, NotFoundError
from evalforge.evaluators.base import Evaluator
from evalforge.evaluators.judge import JudgeClient
from evalforge.evaluators.registry import build_evaluators
from evalforge.providers.pricing import resolve_pricing
from evalforge.providers.registry import build_provider
from evalforge.regression.compare import RegressionReport, RegressionThresholds, compare
from evalforge.regression.gates import GateResult
from evalforge.services.datasets import DatasetService
from evalforge.services.projects import ProjectService
from evalforge.storage.db import Database
from evalforge.storage.models import (
    DatasetVersion,
    Experiment,
    ExperimentResult,
    MetricResult,
    Project,
)
from evalforge.utils.logging import get_logger
from evalforge.version import __version__

log = get_logger("experiments")

# In-process registry so running experiments can be cancelled.
_ACTIVE: dict[str, ExperimentRunner] = {}
# Evaluator objects for prepared-but-not-yet-executed experiments (SDK can pass instances).
_PENDING_EVALUATORS: dict[str, list[Evaluator]] = {}

ProgressCallback = Callable[[int, int], None]
FLUSH_EVERY = 25


def result_from_row(row: ExperimentResult) -> CaseResult:
    return CaseResult(
        case_id=row.case_id,
        status=CaseStatus(row.status),
        input=row.input,
        expected_output=row.expected_output,
        output=row.output,
        error=row.error,
        error_type=row.error_type,
        latency_ms=row.latency_ms,
        usage=TokenUsage(input_tokens=row.input_tokens, output_tokens=row.output_tokens),
        cost_usd=row.cost_usd,
        retries=row.retries,
        tags=row.tags or [],
        metrics=[
            MetricScore(
                name=m.name,
                kind=ScoreKind(m.kind),
                status=MetricStatus(m.status),
                score=m.score,
                threshold=m.threshold,
                evaluator_version=m.evaluator_version,
                reason=m.reason,
                details=m.details or {},
                cost_usd=m.cost_usd,
            )
            for m in row.metrics
        ],
    )


def experiment_dict(e: Experiment) -> dict[str, Any]:
    return {
        "id": e.id,
        "project_id": e.project_id,
        "name": e.name,
        "kind": e.kind,
        "status": e.status,
        "model_name": e.model_name,
        "group_id": e.group_id,
        "dataset_version_id": e.dataset_version_id,
        "total_cases": e.total_cases,
        "completed_cases": e.completed_cases,
        "progress": (e.completed_cases / e.total_cases) if e.total_cases else 0.0,
        "summary": e.summary,
        "reproducibility": e.reproducibility,
        "error": e.error,
        "gate_passed": e.gate_passed,
        "gate_result": e.gate_result,
        "created_at": e.created_at,
        "started_at": e.started_at,
        "finished_at": e.finished_at,
    }


def _result_row(experiment_id: str, r: CaseResult) -> ExperimentResult:
    row = ExperimentResult(
        experiment_id=experiment_id,
        case_id=r.case_id,
        status=r.status.value,
        input=r.input,
        expected_output=r.expected_output,
        output=r.output,
        error=r.error,
        error_type=r.error_type,
        latency_ms=r.latency_ms,
        input_tokens=r.usage.input_tokens,
        output_tokens=r.usage.output_tokens,
        cost_usd=r.cost_usd,
        retries=r.retries,
        tags=r.tags,
    )
    row.metrics = [
        MetricResult(
            name=m.name,
            kind=m.kind.value,
            status=m.status.value,
            score=m.score,
            threshold=m.threshold,
            evaluator_version=m.evaluator_version,
            reason=m.reason,
            details=m.details,
            cost_usd=m.cost_usd,
        )
        for m in r.metrics
    ]
    return row


class ExperimentService:
    def __init__(self, db: Database) -> None:
        self.db = db

    # ------------------------------------------------------------------ prepare

    def prepare(
        self,
        project_ref: str,
        dataset_ref: str,
        model_name: str,
        evaluators: builtins.list[dict[str, Any] | Evaluator],
        *,
        dataset_version: int | None = None,
        settings: RunSettings | None = None,
        judge_model: str | None = None,
        name: str | None = None,
        group_id: str | None = None,
        case_ids: builtins.list[str] | None = None,
        kind: str = "evaluation",
        allow_custom_code: bool = False,
        base_dir: Path | None = None,
        model_override: ModelConfig | None = None,
    ) -> str:
        instances = [e for e in evaluators if isinstance(e, Evaluator)]
        specs = [e for e in evaluators if isinstance(e, dict)]
        built = build_evaluators(specs, allow_custom_code=allow_custom_code, base_dir=base_dir)
        all_evaluators = instances + built
        settings = settings or RunSettings()
        with self.db.session() as s:
            projects = ProjectService(s)
            project = projects.get(project_ref)
            ds = DatasetService(s).get(project, dataset_ref)
            version = DatasetService(s).version(ds, dataset_version)
            model = model_override or projects.model(project, model_name)
            provider = projects.provider_spec(project, model.provider)
            if judge_model:
                projects.model(project, judge_model)  # validate early
            total = (
                version.case_count
                if case_ids is None
                else len(set(case_ids) & {c.id for c in DatasetService(s).iter_cases(version)})
            )
            deterministic = all(e.kind == ScoreKind.DETERMINISTIC for e in all_evaluators) and (
                provider.type == "mock" or (model.temperature == 0 and model.seed is not None)
            )
            record = ReproducibilityRecord(
                evalforge_version=__version__,
                dataset_name=ds.name,
                dataset_version=version.version,
                dataset_hash=version.content_hash,
                model_config_snapshot=model,
                provider_type=provider.type,
                provider_base_url=provider.base_url,
                evaluators=[e.spec() for e in all_evaluators],
                run_settings=settings,
                reproducibility="exact" if deterministic else "best_effort",
                python_version=platform.python_version(),
                started_at=datetime.now(UTC),
            )
            exp = Experiment(
                project_id=project.id,
                name=name or f"{model.name} on {ds.name} v{version.version}",
                kind=kind,
                status=ExperimentStatus.QUEUED.value,
                dataset_version_id=version.id,
                model_name=model.name,
                group_id=group_id,
                total_cases=total,
                reproducibility={
                    **record.model_dump(mode="json"),
                    "judge_model": judge_model,
                    "case_ids": case_ids,
                },
            )
            s.add(exp)
            s.flush()
            _PENDING_EVALUATORS[exp.id] = all_evaluators
            return exp.id

    # ------------------------------------------------------------------ execute

    async def execute(
        self,
        experiment_id: str,
        *,
        on_progress: ProgressCallback | None = None,
        retry_only: set[str] | None = None,
    ) -> ExperimentSummary:
        with self.db.session() as s:
            exp = self._get(s, experiment_id)
            if exp.status == ExperimentStatus.CANCELLED.value:
                raise ConflictError("experiment was cancelled before it started")
            project = s.get(Project, exp.project_id)
            assert project is not None
            rec = exp.reproducibility
            model = ModelConfig.model_validate(rec["model_config_snapshot"])
            projects = ProjectService(s)
            provider_spec = projects.provider_spec(project, model.provider)
            judge_cfg = (
                projects.model(project, rec["judge_model"]) if rec.get("judge_model") else None
            )
            judge_spec = projects.provider_spec(project, judge_cfg.provider) if judge_cfg else None
            pricing = resolve_pricing(model, (project.settings or {}).get("pricing"))
            version_id = exp.dataset_version_id
            only = retry_only or (set(rec["case_ids"]) if rec.get("case_ids") else None)
            exp.status = ExperimentStatus.RUNNING.value
            exp.started_at = exp.started_at or datetime.now(UTC)
            exp.error = None

        evaluators = _PENDING_EVALUATORS.pop(experiment_id, None)
        if evaluators is None:  # e.g. reproduce/retry after restart: rebuild from specs
            specs = [
                {k: v for k, v in e.items() if k not in {"version", "kind"}}
                for e in rec["evaluators"]
                if e["type"] != "python"
            ]
            evaluators = build_evaluators(specs)

        settings = RunSettings.model_validate(rec["run_settings"])
        provider = build_provider(provider_spec)
        judge = None
        if judge_cfg and judge_spec:
            judge = JudgeClient(build_provider(judge_spec), judge_cfg, timeout_s=settings.timeout_s)
        runner = ExperimentRunner(
            provider=provider,
            model=model,
            evaluators=evaluators,
            settings=settings,
            judge=judge,
            pricing=pricing,
        )
        _ACTIVE[experiment_id] = runner
        buffer: builtins.list[CaseResult] = []
        done = 0

        def flush() -> None:
            nonlocal done
            if not buffer:
                return
            with self.db.session() as s2:
                s2.add_all(_result_row(experiment_id, r) for r in buffer)
                done_now = len(buffer)
                s2.execute(
                    update(Experiment)
                    .where(Experiment.id == experiment_id)
                    .values(completed_cases=Experiment.completed_cases + done_now)
                )
            done += len(buffer)
            buffer.clear()
            if on_progress:
                on_progress(done, len(only) if only else 0)

        def on_result(r: CaseResult) -> None:
            buffer.append(r)
            if len(buffer) >= FLUSH_EVERY:
                flush()

        try:
            with self.db.session() as s:
                version = s.get(DatasetVersion, version_id)
                if version is None:
                    raise NotFoundError("dataset version for this experiment was deleted")
                cases = list(DatasetService(s).iter_cases(version, only=only))
            await runner.run(cases, on_result=on_result)
            flush()
            status = (
                ExperimentStatus.CANCELLED
                if runner.cancel_event.is_set()
                else ExperimentStatus.COMPLETED
            )
            error = None
        except Exception as exc:
            flush()
            log.exception("experiment failed", extra={"experiment_id": experiment_id})
            status, error = ExperimentStatus.FAILED, f"{type(exc).__name__}: {exc}"
        finally:
            _ACTIVE.pop(experiment_id, None)
            await provider.aclose()
            if judge is not None:
                await judge.provider.aclose()

        summary = self.recompute_summary(experiment_id)
        with self.db.session() as s:
            exp = self._get(s, experiment_id)
            exp.status, exp.error = status.value, error
            exp.finished_at = datetime.now(UTC)
            rec = dict(exp.reproducibility)
            rec["finished_at"] = exp.finished_at.isoformat()
            exp.reproducibility = rec
        return summary

    def recompute_summary(self, experiment_id: str) -> ExperimentSummary:
        builder = SummaryBuilder()
        with self.db.session() as s:
            for result in self.iter_results(s, experiment_id):
                builder.add(result)
            summary = builder.build()
            exp = self._get(s, experiment_id)
            exp.summary = summary.model_dump(mode="json")
            exp.completed_cases = summary.total_cases
        return summary

    # ------------------------------------------------------------------ control

    def cancel(self, experiment_id: str) -> str:
        runner = _ACTIVE.get(experiment_id)
        if runner is not None:
            runner.cancel()
            return "cancelling"
        with self.db.session() as s:
            exp = self._get(s, experiment_id)
            if exp.status == ExperimentStatus.QUEUED.value:
                exp.status = ExperimentStatus.CANCELLED.value
                exp.finished_at = datetime.now(UTC)
                _PENDING_EVALUATORS.pop(experiment_id, None)
                return "cancelled"
            raise ConflictError(f"experiment is {exp.status}; nothing to cancel")

    async def retry_failed(self, experiment_id: str) -> ExperimentSummary:
        with self.db.session() as s:
            exp = self._get(s, experiment_id)
            if exp.status == ExperimentStatus.RUNNING.value:
                raise ConflictError("experiment is still running")
            failed = set(
                s.scalars(
                    select(ExperimentResult.case_id).where(
                        ExperimentResult.experiment_id == experiment_id,
                        ExperimentResult.status.in_(
                            [CaseStatus.ERROR.value, CaseStatus.FAIL.value]
                        ),
                    )
                )
            )
            if not failed:
                return ExperimentSummary.model_validate(exp.summary)
            for row in s.scalars(
                select(ExperimentResult).where(
                    ExperimentResult.experiment_id == experiment_id,
                    ExperimentResult.case_id.in_(failed),
                )
            ):
                s.delete(row)
            exp.completed_cases = max(0, exp.completed_cases - len(failed))
        return await self.execute(experiment_id, retry_only=failed)

    def reproduce(self, experiment_id: str, *, name: str | None = None) -> str:
        """Create a new experiment from the exact recorded configuration snapshot."""
        with self.db.session() as s:
            src = self._get(s, experiment_id)
            rec = src.reproducibility
            if not src.dataset_version_id:
                raise NotFoundError("source dataset version no longer exists")
            if any(e["type"] == "python" for e in rec["evaluators"]):
                raise ConflictError(
                    "experiment used in-process Python evaluators; reproduce it "
                    "from the SDK by passing the same evaluator objects"
                )
            exp = Experiment(
                project_id=src.project_id,
                name=name or f"reproduce of {src.name}",
                kind=src.kind,
                status=ExperimentStatus.QUEUED.value,
                dataset_version_id=src.dataset_version_id,
                model_name=src.model_name,
                group_id=None,
                total_cases=src.total_cases,
                reproducibility={
                    **rec,
                    "reproduced_from": src.id,
                    "started_at": datetime.now(UTC).isoformat(),
                    "finished_at": None,
                },
            )
            s.add(exp)
            s.flush()
            return exp.id

    # ------------------------------------------------------------------ queries

    @staticmethod
    def _get(s: Session, experiment_id: str) -> Experiment:
        exp = s.get(Experiment, experiment_id)
        if exp is None:
            raise NotFoundError(f"experiment '{experiment_id}' not found")
        return exp

    def get(self, experiment_id: str, *, project_id: str | None = None) -> dict[str, Any]:
        with self.db.session() as s:
            exp = self._get(s, experiment_id)
            if project_id is not None and exp.project_id != project_id:
                raise NotFoundError(f"experiment '{experiment_id}' not found")
            return experiment_dict(exp)

    def list(
        self,
        project_id: str | None = None,
        *,
        offset: int = 0,
        limit: int = 50,
        status: str | None = None,
        project_ids: builtins.list[str] | None = None,
    ) -> tuple[builtins.list[dict[str, Any]], int]:
        with self.db.session() as s:
            q = select(Experiment)
            if project_id:
                q = q.where(Experiment.project_id == project_id)
            if project_ids is not None:
                q = q.where(Experiment.project_id.in_(project_ids))
            if status:
                q = q.where(Experiment.status == status)
            total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
            rows = s.scalars(q.order_by(Experiment.created_at.desc()).offset(offset).limit(limit))
            return [experiment_dict(e) for e in rows], total

    def latest(
        self,
        project_id: str,
        *,
        status: str | None = None,
        skip: int = 0,
        kind: str | None = None,
        gate_passed: bool | None = None,
        exclude: str | None = None,
    ) -> str | None:
        with self.db.session() as s:
            q = select(Experiment.id).where(Experiment.project_id == project_id)
            if status:
                q = q.where(Experiment.status == status)
            if gate_passed is not None:
                q = q.where(Experiment.gate_passed.is_(gate_passed))
            if exclude:
                q = q.where(Experiment.id != exclude)
            if kind:
                q = q.where(Experiment.kind == kind)
            return s.scalar(q.order_by(Experiment.created_at.desc()).offset(skip).limit(1))

    @staticmethod
    def iter_results(s: Session, experiment_id: str, batch: int = 500) -> Iterator[CaseResult]:
        q = (
            select(ExperimentResult)
            .where(ExperimentResult.experiment_id == experiment_id)
            .options(selectinload(ExperimentResult.metrics))
            .order_by(ExperimentResult.case_id)
            .execution_options(yield_per=batch)
        )
        for row in s.scalars(q):
            yield result_from_row(row)

    def results(
        self,
        experiment_id: str,
        *,
        offset: int = 0,
        limit: int = 50,
        status: str | None = None,
        search: str | None = None,
    ) -> tuple[builtins.list[CaseResult], int]:
        with self.db.session() as s:
            q = select(ExperimentResult).where(ExperimentResult.experiment_id == experiment_id)
            if status:
                q = q.where(ExperimentResult.status == status)
            if search:
                like = f"%{search.lower()}%"
                q = q.where(
                    or_(
                        func.lower(ExperimentResult.case_id).like(like),
                        func.lower(ExperimentResult.output).like(like),
                    )
                )
            total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
            rows = s.scalars(
                q.options(selectinload(ExperimentResult.metrics))
                .order_by(ExperimentResult.case_id)
                .offset(offset)
                .limit(limit)
            )
            return [result_from_row(r) for r in rows], total

    def review(
        self,
        experiment_id: str,
        case_id: str,
        *,
        status: str,
        note: str = "",
        reviewer: str = "human",
    ) -> CaseResult:
        if status not in {"pass", "fail"}:
            raise ConflictError("review status must be 'pass' or 'fail'")
        with self.db.session() as s:
            row = s.scalar(
                select(ExperimentResult).where(
                    ExperimentResult.experiment_id == experiment_id,
                    ExperimentResult.case_id == case_id,
                )
            )
            if row is None:
                raise NotFoundError(f"result for case '{case_id}' not found")
            for m in list(row.metrics):
                if m.kind == ScoreKind.HUMAN.value:
                    row.metrics.remove(m)
            row.metrics.append(
                MetricResult(
                    name="human_review",
                    kind=ScoreKind.HUMAN.value,
                    status=status,
                    score=1.0 if status == "pass" else 0.0,
                    threshold=1.0,
                    reason=note or None,
                    details={"reviewer": reviewer, "previous_status": row.status},
                )
            )
            row.reviewed_status, row.review_note, row.status = status, note, status
            s.flush()
            result = result_from_row(row)
        self.recompute_summary(experiment_id)
        return result

    def compare(
        self, baseline_id: str, candidate_id: str, thresholds: RegressionThresholds | None = None
    ) -> RegressionReport:
        with self.db.session() as s:
            base, cand = self._get(s, baseline_id), self._get(s, candidate_id)
            if base.project_id != cand.project_id:
                raise ConflictError("experiments belong to different projects")
            for e in (base, cand):
                if not e.summary:
                    raise ConflictError(f"experiment {e.id} has no results yet")
            base_cases = {r.case_id: r for r in self.iter_results(s, baseline_id)}
            cand_cases = {r.case_id: r for r in self.iter_results(s, candidate_id)}
            return compare(
                ExperimentSummary.model_validate(base.summary),
                ExperimentSummary.model_validate(cand.summary),
                base_cases,
                cand_cases,
                thresholds,
                baseline_id=baseline_id,
                candidate_id=candidate_id,
            )

    def record_gate(self, experiment_id: str, result: GateResult) -> None:
        with self.db.session() as s:
            exp = self._get(s, experiment_id)
            exp.gate_passed = result.passed
            exp.gate_result = result.model_dump(mode="json")

    def resolve_ref(self, project_id: str, ref: str, *, exclude: str | None = None) -> str:
        """Resolve 'latest', 'previous', 'latest-success' or an id to an experiment id."""
        completed = ExperimentStatus.COMPLETED.value
        found: str | None
        if ref == "latest":
            found = self.latest(project_id, status=completed, exclude=exclude)
        elif ref == "previous":
            # "previous" = the run before the candidate; if the candidate is already
            # excluded, the most recent remaining run is the previous one.
            found = self.latest(
                project_id, status=completed, skip=0 if exclude else 1, exclude=exclude
            )
        elif ref == "latest-success":
            found = self.latest(project_id, status=completed, gate_passed=True, exclude=exclude)
            if found is None:  # no gated runs yet: fall back to any completed run
                found = self.latest(project_id, status=completed, exclude=exclude)
        else:
            found = self.get(ref, project_id=project_id)["id"]
        if found is None:
            raise NotFoundError(f"no experiment matches '{ref}'")
        return found

    def delete(self, experiment_id: str) -> None:
        with self.db.session() as s:
            s.delete(self._get(s, experiment_id))

    def purge_raw_io(self, *, older_than_days: int, project_id: str | None = None) -> int:
        """Retention: clear stored inputs/outputs older than N days; scores are kept."""
        cutoff = datetime.now(UTC) - timedelta(days=older_than_days)
        with self.db.session() as s:
            exp_ids = select(Experiment.id).where(Experiment.created_at < cutoff)
            if project_id:
                exp_ids = exp_ids.where(Experiment.project_id == project_id)
            res = s.execute(
                update(ExperimentResult)
                .where(ExperimentResult.experiment_id.in_(exp_ids))
                .values(input=None, output=None, expected_output=None)
            )
            return res.rowcount or 0  # type: ignore[attr-defined]

    def delete_project_results(self, project_id: str) -> None:
        with self.db.session() as s:
            s.execute(delete(Experiment).where(Experiment.project_id == project_id))
