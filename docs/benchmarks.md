# Benchmarks

EvalForge does not publish model-quality leaderboards. Its benchmarks measure the
platform itself, and every number below comes from an actual run with its raw output
committed.

## Engine overhead (mock provider)

`benchmarks/engine_overhead.py` evaluates N cases with the deterministic mock provider
(near-zero model latency), four evaluators (`not_empty`, `contains`,
`answer_correctness`, `length`), concurrency 16, and SQLite persistence.

| Cases | Time | Throughput |
|---|---|---|
| 1,000 | 0.8 s | 1,212 cases/s |
| 5,000 | 4.6 s | 1,083 cases/s |
| 10,000 | 9.0 s | 1,109 cases/s |

Peak RSS: 139.5 MB for the whole process across all three runs. Environment: Linux
x86_64 sandbox with 2 vCPUs, Python 3.13.18, EvalForge 0.1.0. Raw output:
[`benchmarks/results/2026-11-27-engine-overhead.json`](../benchmarks/results/2026-11-27-engine-overhead.json).

Results stream to storage in batches and summaries are aggregated incrementally, so
memory grows slowly with case count (8 bytes per case for latency percentiles).

```bash
python benchmarks/engine_overhead.py --cases 1000 5000 10000 --concurrency 16
```

## Not run

| Benchmark | Status |
|---|---|
| Real-provider latency/throughput (OpenAI, Anthropic, Gemini, Ollama) | **NOT RUN**: no credentials or local models in the development environment |
| PostgreSQL throughput | **NOT RUN** (functional tests pass on PostgreSQL 16) |
| Dashboard rendering with >1,000 cases per run | **NOT RUN** (the verdict strip caps at 1,000 cells) |

## Reproducibility of evaluation results

- **Exact** reproducibility: mock provider (or temperature 0 with a seed on providers
  that honour it) plus deterministic evaluators. Re-running gives identical scores.
- **Best effort**: anything involving a hosted model or a model judge. Outputs can change
  between runs even with identical settings. Compare distributions, not single runs.
