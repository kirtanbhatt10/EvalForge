"""Dataset Studio service: immutable versions, paging, search, duplication."""

from __future__ import annotations

import builtins
from collections.abc import Iterator
from typing import Any

from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.orm import Session

from evalforge.core.models import TestCase
from evalforge.datasets.io import content_hash, validate_cases
from evalforge.errors import ConflictError, NotFoundError
from evalforge.storage.models import Dataset, DatasetVersion, Project, TestCaseRow


def case_from_row(row: TestCaseRow) -> TestCase:
    return TestCase(
        id=row.case_id,
        input=row.input,
        expected_output=row.expected_output,
        context=row.context or [],
        metadata=row.meta or {},
        tags=row.tags or [],
    )


def dataset_dict(d: Dataset) -> dict[str, Any]:
    latest = d.versions[-1] if d.versions else None
    return {
        "id": d.id,
        "project_id": d.project_id,
        "name": d.name,
        "description": d.description,
        "kind": d.kind,
        "latest_version": d.latest_version,
        "case_count": latest.case_count if latest else 0,
        "content_hash": latest.content_hash if latest else None,
        "created_at": d.created_at,
        "updated_at": d.updated_at,
    }


def version_dict(v: DatasetVersion) -> dict[str, Any]:
    return {
        "id": v.id,
        "version": v.version,
        "content_hash": v.content_hash,
        "case_count": v.case_count,
        "note": v.note,
        "created_at": v.created_at,
    }


class DatasetService:
    def __init__(self, session: Session) -> None:
        self.s = session

    def create(
        self,
        project: Project,
        name: str,
        cases: builtins.list[TestCase],
        *,
        description: str = "",
        kind: str = "general",
        note: str = "initial",
    ) -> Dataset:
        if self.s.scalar(
            select(Dataset).where(Dataset.project_id == project.id, Dataset.name == name)
        ):
            raise ConflictError(f"dataset '{name}' already exists in '{project.slug}'")
        ds = Dataset(project_id=project.id, name=name, description=description, kind=kind)
        self.s.add(ds)
        self.s.flush()
        self.add_version(ds, cases, note=note)
        return ds

    def add_version(
        self, ds: Dataset, cases: builtins.list[TestCase], *, note: str = ""
    ) -> DatasetVersion:
        cases = validate_cases([c.model_dump() for c in cases])
        digest = content_hash(cases)
        latest = ds.versions[-1] if ds.versions else None
        if latest is not None and latest.content_hash == digest:
            return latest  # identical content: no new version
        version = DatasetVersion(
            dataset_id=ds.id,
            version=ds.latest_version + 1,
            content_hash=digest,
            case_count=len(cases),
            note=note,
        )
        self.s.add(version)
        self.s.flush()
        self.s.add_all(
            TestCaseRow(
                version_id=version.id,
                case_id=c.id,
                position=i,
                input=c.input,
                expected_output=c.expected_output,
                context=c.context,
                meta=c.metadata,
                tags=c.tags,
            )
            for i, c in enumerate(cases)
        )
        ds.latest_version = version.version
        self.s.flush()
        self.s.refresh(ds)
        return version

    def upsert(
        self, project: Project, name: str, cases: builtins.list[TestCase], **kw: Any
    ) -> Dataset:
        ds = self.find(project, name)
        if ds is None:
            return self.create(project, name, cases, **kw)
        self.add_version(ds, cases, note=kw.get("note", "update"))
        return ds

    def find(self, project: Project, ref: str) -> Dataset | None:
        return self.s.scalar(
            select(Dataset).where(
                Dataset.project_id == project.id, or_(Dataset.id == ref, Dataset.name == ref)
            )
        )

    def get(self, project: Project, ref: str) -> Dataset:
        ds = self.find(project, ref)
        if ds is None:
            raise NotFoundError(f"dataset '{ref}' not found in '{project.slug}'")
        return ds

    def list(self, project: Project) -> builtins.list[Dataset]:
        return list(
            self.s.scalars(
                select(Dataset)
                .where(Dataset.project_id == project.id)
                .order_by(Dataset.updated_at.desc())
            )
        )

    def version(self, ds: Dataset, number: int | None = None) -> DatasetVersion:
        number = number or ds.latest_version
        v = next((v for v in ds.versions if v.version == number), None)
        if v is None:
            raise NotFoundError(f"dataset '{ds.name}' has no version {number}")
        return v

    def iter_cases(
        self, version: DatasetVersion, *, only: set[str] | None = None, batch: int = 500
    ) -> Iterator[TestCase]:
        q = (
            select(TestCaseRow)
            .where(TestCaseRow.version_id == version.id)
            .order_by(TestCaseRow.position)
            .execution_options(yield_per=batch)
        )
        if only is not None:
            q = q.where(TestCaseRow.case_id.in_(only))
        for row in self.s.scalars(q):
            yield case_from_row(row)

    def page_cases(
        self,
        version: DatasetVersion,
        *,
        offset: int = 0,
        limit: int = 50,
        search: str | None = None,
        tag: str | None = None,
    ) -> tuple[builtins.list[TestCase], int]:
        q = select(TestCaseRow).where(TestCaseRow.version_id == version.id)
        if search:
            like = f"%{search.lower()}%"
            q = q.where(
                or_(
                    func.lower(TestCaseRow.case_id).like(like),
                    func.lower(cast(TestCaseRow.input, String)).like(like),
                    func.lower(cast(TestCaseRow.expected_output, String)).like(like),
                )
            )
        if tag:
            q = q.where(cast(TestCaseRow.tags, String).like(f'%"{tag}"%'))
        total = self.s.scalar(select(func.count()).select_from(q.subquery())) or 0
        rows = self.s.scalars(q.order_by(TestCaseRow.position).offset(offset).limit(limit))
        return [case_from_row(r) for r in rows], total

    def duplicate(self, project: Project, ref: str, new_name: str) -> Dataset:
        src = self.get(project, ref)
        cases = list(self.iter_cases(self.version(src)))
        return self.create(
            project,
            new_name,
            cases,
            description=src.description,
            kind=src.kind,
            note=f"duplicated from {src.name} v{src.latest_version}",
        )

    def delete(self, project: Project, ref: str) -> None:
        self.s.delete(self.get(project, ref))
