"""Promote failures to permanent regression tests and run regression suites."""

from __future__ import annotations

import builtins
from typing import Any

from sqlalchemy import select

from evalforge.core.models import CaseStatus, TestCase
from evalforge.errors import NotFoundError
from evalforge.services.datasets import DatasetService
from evalforge.services.projects import ProjectService
from evalforge.storage.db import Database
from evalforge.storage.models import (
    DatasetVersion,
    Experiment,
    ExperimentResult,
    RegressionCase,
    TestCaseRow,
)


def regression_dataset_name(suite: str) -> str:
    return f"regression-{suite}"


def case_dict(r: RegressionCase) -> dict[str, Any]:
    return {
        "id": r.id,
        "suite": r.suite,
        "case_id": r.case_id,
        "case": r.case,
        "source_experiment_id": r.source_experiment_id,
        "baseline_output": r.baseline_output,
        "failing_output": r.failing_output,
        "reason": r.reason,
        "created_at": r.created_at,
    }


class RegressionService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def save_from_experiment(
        self,
        experiment_id: str,
        *,
        case_ids: builtins.list[str] | None = None,
        suite: str = "default",
        baseline_experiment_id: str | None = None,
        reason: str = "",
    ) -> builtins.list[dict[str, Any]]:
        """Save failing (or explicitly listed) cases as permanent regression tests."""
        with self.db.session() as s:
            exp = s.get(Experiment, experiment_id)
            if exp is None:
                raise NotFoundError(f"experiment '{experiment_id}' not found")
            q = select(ExperimentResult).where(ExperimentResult.experiment_id == experiment_id)
            if case_ids:
                q = q.where(ExperimentResult.case_id.in_(case_ids))
            else:
                q = q.where(
                    ExperimentResult.status.in_([CaseStatus.FAIL.value, CaseStatus.ERROR.value])
                )
            results = {r.case_id: r for r in s.scalars(q)}
            if not results:
                return []
            source_rows = {
                row.case_id: row
                for row in s.scalars(
                    select(TestCaseRow).where(
                        TestCaseRow.version_id == exp.dataset_version_id,
                        TestCaseRow.case_id.in_(results),
                    )
                )
            }
            baseline_outputs: dict[str, str | None] = {}
            if baseline_experiment_id:
                baseline_outputs = {
                    r.case_id: r.output
                    for r in s.scalars(
                        select(ExperimentResult).where(
                            ExperimentResult.experiment_id == baseline_experiment_id,
                            ExperimentResult.case_id.in_(results),
                        )
                    )
                }
            saved = []
            for case_id, res in results.items():
                src = source_rows.get(case_id)
                if src is None:
                    continue
                case = TestCase(
                    id=src.case_id,
                    input=src.input,
                    expected_output=src.expected_output,
                    context=src.context or [],
                    metadata={**(src.meta or {}), "regression_source": experiment_id},
                    tags=sorted({*(src.tags or []), "regression"}),
                )
                row = s.scalar(
                    select(RegressionCase).where(
                        RegressionCase.project_id == exp.project_id,
                        RegressionCase.suite == suite,
                        RegressionCase.case_id == case_id,
                    )
                )
                if row is None:
                    row = RegressionCase(
                        project_id=exp.project_id, suite=suite, case_id=case_id, case={}
                    )
                    s.add(row)
                failed_metrics = [m.name for m in res.metrics if m.status in {"fail", "error"}]
                row.case = case.model_dump(mode="json")
                row.source_experiment_id = experiment_id
                row.failing_output = res.output
                row.baseline_output = baseline_outputs.get(case_id)
                row.reason = reason or (
                    f"failed: {', '.join(failed_metrics)}"
                    if failed_metrics
                    else res.error or "saved"
                )
                saved.append(row)
            s.flush()
            self._sync_dataset(s, exp.project_id, suite)
            return [case_dict(r) for r in saved]

    def _sync_dataset(self, s, project_id: str, suite: str) -> None:
        rows = s.scalars(
            select(RegressionCase)
            .where(RegressionCase.project_id == project_id, RegressionCase.suite == suite)
            .order_by(RegressionCase.created_at)
        )
        cases = [TestCase.model_validate(r.case) for r in rows]
        if not cases:
            return
        project = ProjectService(s).get(project_id)
        DatasetService(s).upsert(
            project,
            regression_dataset_name(suite),
            cases,
            kind="regression",
            description=f"Regression suite '{suite}'",
            note=f"{len(cases)} saved regression case(s)",
        )

    def list(self, project_ref: str, suite: str | None = None) -> builtins.list[dict[str, Any]]:
        with self.db.session() as s:
            project = ProjectService(s).get(project_ref)
            q = select(RegressionCase).where(RegressionCase.project_id == project.id)
            if suite:
                q = q.where(RegressionCase.suite == suite)
            return [case_dict(r) for r in s.scalars(q.order_by(RegressionCase.created_at))]

    def suites(self, project_ref: str) -> dict[str, int]:
        out: dict[str, int] = {}
        for c in self.list(project_ref):
            out[c["suite"]] = out.get(c["suite"], 0) + 1
        return out

    def delete_case(self, project_ref: str, suite: str, case_id: str) -> None:
        with self.db.session() as s:
            project = ProjectService(s).get(project_ref)
            row = s.scalar(
                select(RegressionCase).where(
                    RegressionCase.project_id == project.id,
                    RegressionCase.suite == suite,
                    RegressionCase.case_id == case_id,
                )
            )
            if row is None:
                raise NotFoundError(f"regression case '{case_id}' not found in '{suite}'")
            s.delete(row)
            s.flush()
            self._sync_dataset(s, project.id, suite)

    def dataset_for_suite(self, project_ref: str, suite: str) -> str:
        with self.db.session() as s:
            project = ProjectService(s).get(project_ref)
            ds = DatasetService(s).find(project, regression_dataset_name(suite))
            if ds is None or not s.scalar(
                select(DatasetVersion).where(DatasetVersion.dataset_id == ds.id)
            ):
                raise NotFoundError(f"regression suite '{suite}' has no saved cases")
            return ds.name
