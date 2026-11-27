"""Cost/performance analytics and overview metrics, computed from stored summaries."""

from __future__ import annotations

from typing import Any

from sqlalchemy import func, select

from evalforge.storage.db import Database
from evalforge.storage.models import (
    Experiment,
    Project,
    RegressionCase,
    SecurityFinding,
    SecurityScan,
)


class AnalyticsService:
    def __init__(self, db: Database) -> None:
        self.db = db

    def experiment_series(
        self, project_ids: list[str] | None, limit: int = 200
    ) -> list[dict[str, Any]]:
        with self.db.session() as s:
            q = select(Experiment).where(Experiment.summary.is_not(None))
            if project_ids is not None:
                q = q.where(Experiment.project_id.in_(project_ids))
            rows = list(s.scalars(q.order_by(Experiment.created_at.desc()).limit(limit)))
            out = []
            for e in reversed(rows):
                sm = e.summary or {}
                rec = e.reproducibility or {}
                snap = rec.get("model_config_snapshot") or {}
                total = sm.get("total_cases") or 0
                out.append(
                    {
                        "experiment_id": e.id,
                        "name": e.name,
                        "project_id": e.project_id,
                        "model_name": e.model_name,
                        "model": snap.get("model"),
                        "provider": rec.get("provider_type"),
                        "created_at": e.created_at,
                        "status": e.status,
                        "total_cases": total,
                        "pass_rate": sm.get("pass_rate"),
                        "latency_p50_ms": sm.get("latency_p50_ms"),
                        "latency_p95_ms": sm.get("latency_p95_ms"),
                        "input_tokens": sm.get("input_tokens", 0),
                        "output_tokens": sm.get("output_tokens", 0),
                        "total_cost_usd": sm.get("total_cost_usd", 0.0),
                        "cost_per_100_cases_usd": sm.get("cost_per_100_cases_usd", 0.0),
                        "errors": sm.get("errored", 0),
                        "retries": sm.get("retries", 0),
                        "requests": total + (sm.get("retries") or 0),
                    }
                )
            return out

    def by_model(self, series: list[dict[str, Any]]) -> list[dict[str, Any]]:
        groups: dict[str, list[dict[str, Any]]] = {}
        for row in series:
            groups.setdefault(row["model_name"], []).append(row)

        def avg(rows: list[dict[str, Any]], key: str) -> float | None:
            vals = [r[key] for r in rows if r.get(key) is not None]
            return sum(vals) / len(vals) if vals else None

        out = []
        for name, rows in groups.items():
            cases = sum(r["total_cases"] for r in rows)
            cost = sum(r["total_cost_usd"] for r in rows)
            out.append(
                {
                    "model_name": name,
                    "experiments": len(rows),
                    "cases": cases,
                    "avg_pass_rate": avg(rows, "pass_rate"),
                    "avg_latency_p95_ms": avg(rows, "latency_p95_ms"),
                    "total_cost_usd": round(cost, 6),
                    "cost_per_100_cases_usd": round(cost / cases * 100, 6) if cases else 0.0,
                    "tokens": sum(r["input_tokens"] + r["output_tokens"] for r in rows),
                    "errors": sum(r["errors"] for r in rows),
                    "retries": sum(r["retries"] for r in rows),
                }
            )
        return sorted(out, key=lambda r: r["model_name"])

    def overview(self, project_ids: list[str] | None) -> dict[str, Any]:
        with self.db.session() as s:

            def scoped(q, col):  # type: ignore[no-untyped-def]
                return q.where(col.in_(project_ids)) if project_ids is not None else q

            exps = list(
                s.scalars(
                    scoped(select(Experiment), Experiment.project_id).where(
                        Experiment.summary.is_not(None)
                    )
                )
            )
            passed = sum((e.summary or {}).get("passed", 0) for e in exps)
            failed = sum(
                (e.summary or {}).get("failed", 0) + (e.summary or {}).get("errored", 0)
                for e in exps
            )
            rates = [(e.summary or {}).get("pass_rate") for e in exps]
            rates = [r for r in rates if r is not None]
            findings = (
                s.scalar(
                    scoped(
                        select(func.count(SecurityFinding.id))
                        .join(SecurityScan)
                        .where(SecurityFinding.result == "fail"),
                        SecurityScan.project_id,
                    )
                )
                or 0
            )
            regressions = (
                s.scalar(scoped(select(func.count(RegressionCase.id)), RegressionCase.project_id))
                or 0
            )
            projects = s.scalar(scoped(select(func.count(Project.id)), Project.id)) or 0
            total_exps = (
                s.scalar(scoped(select(func.count(Experiment.id)), Experiment.project_id)) or 0
            )
            return {
                "projects": projects,
                "total_experiments": total_exps,
                "average_pass_rate": sum(rates) / len(rates) if rates else None,
                "passing_cases": passed,
                "failed_cases": failed,
                "security_findings": findings,
                "regression_cases": regressions,
                "estimated_total_cost_usd": round(
                    sum((e.summary or {}).get("total_cost_usd", 0.0) for e in exps), 6
                ),
                "cost_is_estimate": True,
            }
