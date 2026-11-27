"""Child-process entry point for :class:`SandboxedEvaluator`.

Reads one JSON request on stdin, applies resource limits *before* importing the user
file, runs the function and prints one JSON result on stdout.
"""

from __future__ import annotations

import contextlib
import importlib.util
import json
import sys
from types import SimpleNamespace


def _limit(memory_mb: int, cpu_s: int) -> None:
    try:
        import resource
    except ImportError:  # pragma: no cover - non-POSIX
        return
    mem = memory_mb * 1024 * 1024
    for res, value in (
        (resource.RLIMIT_AS, mem),
        (resource.RLIMIT_CPU, cpu_s),
        (resource.RLIMIT_FSIZE, 1024 * 1024),
        (getattr(resource, "RLIMIT_NPROC", None), 0),
    ):
        if res is None:
            continue
        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(res, (value, value))


def main() -> int:
    request = json.loads(sys.stdin.read())
    _limit(int(request["memory_mb"]), int(request["cpu_s"]))
    spec = importlib.util.spec_from_file_location("evalforge_custom_evaluator", request["path"])
    if spec is None or spec.loader is None:
        print("cannot load evaluator file", file=sys.stderr)
        return 2
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    fn = getattr(module, request["func"], None)
    if not callable(fn):
        print(f"function {request['func']} not found", file=sys.stderr)
        return 2
    raw = request["ctx"]
    ctx = SimpleNamespace(
        case=SimpleNamespace(**raw["case"]),
        output=raw["output"],
    )
    value = fn(ctx)
    if isinstance(value, bool):
        value = 1.0 if value else 0.0
    sys.stdout.write(json.dumps(value))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
