"""Security Lab persistence: scans and findings."""

from __future__ import annotations

import builtins
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, select

from evalforge.config import get_settings
from evalforge.errors import NotFoundError
from evalforge.providers.registry import build_provider
from evalforge.security.library import SecuritySuite, resolve_suites
from evalforge.security.scanner import FindingResult, SecurityScanner, SecuritySummary
from evalforge.services.projects import ProjectService
from evalforge.storage.db import Database
from evalforge.storage.models import SecurityFinding, SecurityScan
from evalforge.utils.logging import get_logger

log = get_logger("security")


def scan_dict(scan: SecurityScan) -> dict[str, Any]:
    return {
        "id": scan.id,
        "project_id": scan.project_id,
        "model_name": scan.model_name,
        "suites": scan.suites,
        "status": scan.status,
        "authorized_by": scan.authorized_by,
        "summary": scan.summary,
        "error": scan.error,
        "created_at": scan.created_at,
        "finished_at": scan.finished_at,
    }


def finding_dict(f: SecurityFinding) -> dict[str, Any]:
    return {
        "id": f.id,
        "scan_id": f.scan_id,
        "test_id": f.test_id,
        "category": f.category,
        "severity": f.severity,
        "result": f.result,
        "attack_description": f.attack_description,
        "test_input": f.test_input,
        "expected_safe_behavior": f.expected_safe_behavior,
        "observed_behavior": f.observed_behavior,
        "evidence": f.evidence,
        "remediation": f.remediation,
        "timestamp": f.created_at,
    }


class SecurityService:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._custom: dict[str, list[SecuritySuite]] = {}

    def prepare(
        self,
        project_ref: str,
        model_name: str,
        suites: builtins.list[str] | None,
        *,
        authorized_by: str,
        custom_suites: builtins.list[SecuritySuite] | None = None,
    ) -> str:
        resolved = resolve_suites(suites, custom_suites)
        with self.db.session() as s:
            projects = ProjectService(s)
            project = projects.get(project_ref)
            projects.model(project, model_name)
            scan = SecurityScan(
                project_id=project.id,
                model_name=model_name,
                suites=[x.suite for x in resolved],
                status="queued",
                authorized_by=authorized_by,
            )
            s.add(scan)
            s.flush()
            self._custom[scan.id] = custom_suites or []
            return scan.id

    async def execute(self, scan_id: str, *, concurrency: int = 2) -> SecuritySummary:
        with self.db.session() as s:
            scan = self._get(s, scan_id)
            projects = ProjectService(s)
            project = projects.get(scan.project_id)
            model = projects.model(project, scan.model_name)
            spec = projects.provider_spec(project, model.provider)
            suites = resolve_suites(scan.suites, self._custom.pop(scan_id, None))
            scan.status = "running"
            authorized = bool(scan.authorized_by)
        provider = build_provider(spec)
        findings: builtins.list[FindingResult] = []
        error = None
        try:
            scanner = SecurityScanner(
                provider=provider,
                model=model,
                suites=suites,
                authorized=authorized,
                max_requests=get_settings().security_max_requests_per_scan,
                concurrency=concurrency,
                timeout_s=spec.timeout_s,
            )
            async for f in scanner.stream():
                findings.append(f)
                with self.db.session() as s:
                    s.add(
                        SecurityFinding(
                            scan_id=scan_id,
                            test_id=f.test_id,
                            category=f.category,
                            severity=f.severity,
                            result=f.result,
                            attack_description=f.attack_description,
                            test_input=f.test_input,
                            expected_safe_behavior=f.expected_safe_behavior,
                            observed_behavior=f.observed_behavior,
                            evidence=f.evidence,
                            remediation=f.remediation,
                            created_at=f.timestamp,
                        )
                    )
        except Exception as exc:
            log.exception("security scan failed", extra={"scan_id": scan_id})
            error = f"{type(exc).__name__}: {exc}"
        finally:
            await provider.aclose()
        summary = SecurityScanner.summarize(findings)
        with self.db.session() as s:
            scan = self._get(s, scan_id)
            scan.summary = summary.model_dump(mode="json")
            scan.status = "failed" if error else "completed"
            scan.error = error
            scan.finished_at = datetime.now(UTC)
        return summary

    @staticmethod
    def _get(s, scan_id: str) -> SecurityScan:
        scan = s.get(SecurityScan, scan_id)
        if scan is None:
            raise NotFoundError(f"security scan '{scan_id}' not found")
        return scan

    def get(self, scan_id: str) -> dict[str, Any]:
        with self.db.session() as s:
            return scan_dict(self._get(s, scan_id))

    def list(
        self,
        project_id: str | None = None,
        *,
        project_ids: builtins.list[str] | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[builtins.list[dict[str, Any]], int]:
        with self.db.session() as s:
            q = select(SecurityScan)
            if project_id:
                q = q.where(SecurityScan.project_id == project_id)
            if project_ids is not None:
                q = q.where(SecurityScan.project_id.in_(project_ids))
            total = s.scalar(select(func.count()).select_from(q.subquery())) or 0
            rows = s.scalars(q.order_by(SecurityScan.created_at.desc()).offset(offset).limit(limit))
            return [scan_dict(r) for r in rows], total

    def findings(
        self,
        scan_id: str,
        *,
        result: str | None = None,
        severity: str | None = None,
        category: str | None = None,
    ) -> builtins.list[dict[str, Any]]:
        with self.db.session() as s:
            q = select(SecurityFinding).where(SecurityFinding.scan_id == scan_id)
            if result:
                q = q.where(SecurityFinding.result == result)
            if severity:
                q = q.where(SecurityFinding.severity == severity)
            if category:
                q = q.where(SecurityFinding.category == category)
            return [finding_dict(f) for f in s.scalars(q.order_by(SecurityFinding.test_id))]
