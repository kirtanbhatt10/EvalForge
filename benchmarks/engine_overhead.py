"""Benchmark: EvalForge engine overhead with the deterministic mock provider.

Measures how fast the runner + deterministic/heuristic evaluators + SQLite persistence
process cases when the model itself costs ~nothing. Real-provider runs are dominated by
model latency; these numbers describe EvalForge's own overhead only.

    python benchmarks/engine_overhead.py --cases 1000 2000 5000 --concurrency 16
"""

from __future__ import annotations

import argparse
import json
import platform
import resource
import tempfile
import time
from pathlib import Path

from evalforge import LocalEvalForge
from evalforge.version import __version__

EVALUATORS = [
    {"type": "not_empty"},
    {"type": "contains"},
    {"type": "answer_correctness"},
    {"type": "length", "max_length": 400},
]


def run(n: int, concurrency: int) -> dict[str, object]:
    with tempfile.TemporaryDirectory() as home:
        forge = LocalEvalForge("bench", home=Path(home))
        forge.add_provider("mock", "mock", options={"behavior": "echo"})
        forge.add_model("echo", provider="mock", model="echo")
        forge.create_dataset(
            "data",
            [
                {
                    "id": f"c{i}",
                    "input": f"question number {i} about apis",
                    "expected_output": "apis",
                }
                for i in range(n)
            ],
        )
        start = time.perf_counter()
        exp = forge.evaluate("data", "echo", EVALUATORS, settings={"concurrency": concurrency})
        elapsed = time.perf_counter() - start
        summary = exp.summary()
        assert summary.total_cases == n
        return {
            "cases": n,
            "concurrency": concurrency,
            "seconds": round(elapsed, 2),
            "cases_per_second": round(n / elapsed, 1),
        }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=int, nargs="+", default=[1000, 2000, 5000])
    ap.add_argument("--concurrency", type=int, default=16)
    args = ap.parse_args()
    results = [run(n, args.concurrency) for n in args.cases]
    peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    print(
        json.dumps(
            {
                "benchmark": "engine_overhead (mock provider, SQLite)",
                "evalforge_version": __version__,
                "python": platform.python_version(),
                "platform": platform.platform(),
                "results": results,
                "peak_rss_mb": round(peak_mb, 1),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
