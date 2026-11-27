"""Remote SDK client for a self-hosted EvalForge server (REST API v1)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from evalforge.core.models import ExperimentSummary, TestCase
from evalforge.errors import (
    AuthorizationError,
    ConfigurationError,
    ConflictError,
    EvalForgeError,
    NotFoundError,
)
from evalforge.evaluators.base import Evaluator
from evalforge.evaluators.custom import PythonEvaluator
from evalforge.tracing.models import Trace


def _raise(resp: httpx.Response) -> None:
    if resp.status_code < 400:
        return
    try:
        detail = resp.json().get("error", {}).get("message", resp.text)
    except ValueError:
        detail = resp.text
    cls: type[EvalForgeError] = {
        401: AuthorizationError,
        403: AuthorizationError,
        404: NotFoundError,
        409: ConflictError,
    }.get(resp.status_code, EvalForgeError)
    raise cls(f"HTTP {resp.status_code}: {detail}")


class RemoteExperiment:
    def __init__(self, client: RemoteEvalForge, data: dict[str, Any]) -> None:
        self._client, self.data, self.id = client, data, data["id"]

    def refresh(self) -> dict[str, Any]:
        self.data = self._client._get(f"/experiments/{self.id}")
        return self.data

    def summary(self) -> ExperimentSummary:
        return ExperimentSummary.model_validate(self.refresh()["summary"])

    def results(self, *, status: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"limit": limit}
        if status:
            params["status"] = status
        return self._client._get(f"/experiments/{self.id}/results", params=params)["items"]


class RemoteEvalForge:
    def __init__(
        self,
        project: str,
        *,
        api_key: str,
        base_url: str,
        timeout_s: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if not api_key:
            raise ConfigurationError("api_key is required for remote mode")
        self.project = project
        self._http = httpx.Client(
            base_url=base_url.rstrip("/") + "/api/v1",
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=timeout_s,
            transport=transport,
        )
        self.project_id = self._resolve_project(project)

    def close(self) -> None:
        self._http.close()

    def _get(self, path: str, **kw: Any) -> Any:
        resp = self._http.get(path, **kw)
        _raise(resp)
        return resp.json()

    def _post(self, path: str, json: Any = None, **kw: Any) -> Any:
        resp = self._http.post(path, json=json, **kw)
        _raise(resp)
        return resp.json()

    def _resolve_project(self, ref: str) -> str:
        try:
            return str(self._get(f"/projects/{ref}")["id"])
        except NotFoundError:
            return str(self._post("/projects", {"name": ref, "slug": ref})["id"])

    def create_dataset(
        self, name: str, cases: list[TestCase | dict[str, Any]], **kw: Any
    ) -> dict[str, Any]:
        payload = {
            "project_id": self.project_id,
            "name": name,
            "cases": [c.model_dump(mode="json") if isinstance(c, TestCase) else c for c in cases],
            **kw,
        }
        return self._post("/datasets", payload)  # type: ignore[no-any-return]

    def evaluate(
        self,
        dataset: str,
        model: str,
        evaluators: list[Evaluator | dict[str, Any] | str],
        *,
        judge: str | None = None,
        wait: bool = True,
        poll_s: float = 1.0,
        timeout_s: float = 3600,
        **settings: Any,
    ) -> RemoteExperiment:
        specs: list[dict[str, Any]] = []
        for e in evaluators:
            if isinstance(e, PythonEvaluator):
                raise ConfigurationError("in-process Python evaluators only work in local mode")
            specs.append(
                e.spec() if isinstance(e, Evaluator) else {"type": e} if isinstance(e, str) else e
            )
        data = self._post(
            "/evaluations/run",
            {
                "project_id": self.project_id,
                "dataset": dataset,
                "model": model,
                "evaluators": specs,
                "judge_model": judge,
                "settings": settings or None,
            },
        )
        exp = RemoteExperiment(self, data)
        deadline = time.monotonic() + timeout_s
        while wait and exp.data["status"] in {"queued", "running"}:
            if time.monotonic() > deadline:
                raise EvalForgeError(f"experiment {exp.id} did not finish in {timeout_s}s")
            time.sleep(poll_s)
            exp.refresh()
        return exp

    def compare(self, baseline: str, candidate: str) -> dict[str, Any]:
        return self._post(
            "/compare",
            {
                "project_id": self.project_id,
                "baseline": baseline,  # type: ignore[no-any-return]
                "candidate": candidate,
            },
        )

    def record_trace(self, trace: Trace) -> dict[str, Any]:
        return self._post(
            "/traces",
            {
                "project_id": self.project_id,  # type: ignore[no-any-return]
                "trace": trace.model_dump(mode="json"),
            },
        )
