"""Custom evaluators.

Two very different trust levels:

1. :class:`PythonEvaluator` / :func:`evaluator` — for SDK users writing evaluators *in
   their own code*. Runs in-process because it is the user's own program.

2. :class:`SandboxedEvaluator` — for evaluators referenced *by configuration*
   (``evalforge.yaml``, CLI). These never run in-process. They execute in a separate
   Python interpreter in isolated mode (``-I``) with CPU-time, memory, file-size and
   process limits, a wall-clock timeout, an empty environment (no API keys inherited)
   and a scratch working directory. They are disabled unless the operator opts in with
   ``allow_custom_code=True`` (CLI: ``--allow-custom-evaluators``).

   Limitations (documented in docs/security-testing.md): this is a defence-in-depth
   boundary, not a hardened sandbox. Network access is not blocked at the OS level;
   run untrusted evaluator code inside a container with ``--network none`` if needed.
   Datasets and API requests can never define or trigger custom code.
"""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import sys
import tempfile
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from evalforge.core.models import MetricScore, MetricStatus, ScoreKind
from evalforge.errors import ConfigurationError
from evalforge.evaluators.base import EvalContext, Evaluator

ScoreFn = Callable[[EvalContext], "float | bool | dict[str, Any] | Awaitable[Any]"]


def _coerce(evaluator: Evaluator, value: Any) -> MetricScore:
    if isinstance(value, bool):
        return evaluator.result(1.0 if value else 0.0)
    if isinstance(value, int | float):
        return evaluator.result(float(value))
    if isinstance(value, dict) and "score" in value:
        score = value["score"]
        return evaluator.result(
            None if score is None else float(score),
            reason=value.get("reason"),
            details=value.get("details") or {},
        )
    return evaluator.result(None, reason=f"custom evaluator returned unsupported {type(value)}")


class PythonEvaluator(Evaluator):
    """Wrap a function ``fn(ctx) -> float | bool | {"score", "reason", "details"}``."""

    type_name = "python"
    kind = ScoreKind.DETERMINISTIC

    def __init__(
        self,
        fn: ScoreFn,
        *,
        kind: ScoreKind = ScoreKind.DETERMINISTIC,
        version: str = "1",
        **kw: Any,
    ) -> None:
        kw.setdefault("name", getattr(fn, "__name__", "custom"))
        super().__init__(**kw)
        self.fn = fn
        self.kind = kind  # type: ignore[misc]
        self.version = version  # type: ignore[misc]

    def params(self) -> dict[str, Any]:
        return {"function": f"{self.fn.__module__}.{getattr(self.fn, '__qualname__', '?')}"}

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        try:
            value = self.fn(ctx)
            if inspect.isawaitable(value):
                value = await value
        except Exception as exc:
            return self.result(
                None, reason=f"{type(exc).__name__}: {exc}", status=MetricStatus.ERROR
            )
        return _coerce(self, value)


def evaluator(
    name: str | None = None, *, threshold: float = 1.0, kind: ScoreKind = ScoreKind.DETERMINISTIC
) -> Callable[[ScoreFn], PythonEvaluator]:
    """Decorator: ``@evaluator(threshold=0.5) def polite(ctx): ...``."""

    def wrap(fn: ScoreFn) -> PythonEvaluator:
        return PythonEvaluator(fn, name=name or fn.__name__, threshold=threshold, kind=kind)

    return wrap


class SandboxedEvaluator(Evaluator):
    """Run ``path/to/file.py:function`` in a resource-limited subprocess."""

    type_name = "custom"
    kind = ScoreKind.DETERMINISTIC

    def __init__(
        self,
        target: str,
        *,
        allow_custom_code: bool = False,
        timeout_s: float = 10.0,
        memory_mb: int = 256,
        base_dir: str | Path | None = None,
        **kw: Any,
    ) -> None:
        super().__init__(**kw)
        if not allow_custom_code:
            raise ConfigurationError(
                "custom code evaluators are disabled. Re-run with --allow-custom-evaluators "
                "(CLI) or allow_custom_code=True only if you trust the evaluator file."
            )
        path_str, _, func = target.rpartition(":")
        if not path_str or not func.isidentifier():
            raise ConfigurationError("custom evaluator target must look like 'file.py:function'")
        path = Path(path_str)
        if not path.is_absolute() and base_dir is not None:
            path = Path(base_dir) / path
        path = path.resolve()
        if path.suffix != ".py" or not path.is_file():
            raise ConfigurationError(f"custom evaluator file not found: {path}")
        self.path, self.func = path, func
        self.timeout_s, self.memory_mb = timeout_s, memory_mb

    def params(self) -> dict[str, Any]:
        return {
            "target": f"{self.path.name}:{self.func}",
            "timeout_s": self.timeout_s,
            "memory_mb": self.memory_mb,
        }

    async def evaluate(self, ctx: EvalContext) -> MetricScore:
        payload = json.dumps(
            {
                "path": str(self.path),
                "func": self.func,
                "memory_mb": self.memory_mb,
                "cpu_s": max(1, int(self.timeout_s)),
                "ctx": {
                    "case": ctx.case.model_dump(mode="json"),
                    "output": ctx.output,
                },
            }
        )
        with tempfile.TemporaryDirectory(prefix="evalforge-sbx-") as scratch:
            proc = await asyncio.create_subprocess_exec(
                sys.executable,
                "-I",
                "-m",
                "evalforge.evaluators._sandbox_runner",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=scratch,
                # Empty environment: provider API keys are never inherited by custom code.
                env={"PATH": os.environ.get("PATH", "")},
            )
            try:
                out, err = await asyncio.wait_for(
                    proc.communicate(payload.encode()), timeout=self.timeout_s
                )
            except TimeoutError:
                proc.kill()
                await proc.wait()
                return self.result(
                    None,
                    reason=f"custom evaluator timed out after {self.timeout_s}s",
                    status=MetricStatus.ERROR,
                )
        if proc.returncode != 0:
            msg = (err.decode(errors="replace").strip().splitlines() or ["crashed"])[-1]
            return self.result(
                None, reason=f"custom evaluator failed: {msg[:300]}", status=MetricStatus.ERROR
            )
        try:
            value = json.loads(out.decode())
        except json.JSONDecodeError:
            return self.result(
                None, reason="custom evaluator printed invalid JSON", status=MetricStatus.ERROR
            )
        return _coerce(self, value)
