# Regression testing and CI quality gates

## Comparing runs

```bash
evalforge compare --baseline latest-success --candidate latest
```

References: an experiment id, `latest` (newest completed run), `previous` (the run
before the candidate), or `latest-success` (newest completed run whose quality gates
passed; falls back to the newest completed run if none were gated).

The comparison never relies only on aggregates:

1. **Per-case:** every case present in both runs is classified as a new failure,
   resolved failure or still failing, with baseline and candidate outputs and per-metric
   score changes.
2. **Per-metric:** mean deltas against `max_metric_drop`.
3. **Pass rate, latency (p95), estimated cost per 100 cases** against thresholds.

Severity:

| Severity | When |
|---|---|
| critical | a new failure in a security/tool metric, or in a case tagged `security`, `critical` or `safety`; or a security/tool metric mean drop |
| high | schema/format regressions, or a large metric drop (over 4× the threshold) |
| medium | accuracy, faithfulness or hallucination regressions; pass-rate drop |
| low | latency or cost regressions |

Thresholds (`evalforge.yaml` → `regression:`): `max_metric_drop` (0.02),
`max_pass_rate_drop` (0.0), `max_latency_increase_pct` (25), `max_cost_increase_pct` (25),
`max_new_failures` (0).

## Turning failures into permanent tests

```bash
evalforge regression save --experiment latest --baseline previous --suite core
evalforge regression run --suite core --model candidate    # exit 1 if any still fail
```

Saving copies each failing case, plus its failing output, the baseline output and the
reason, into `regression_cases`, and syncs a versioned dataset `regression-<suite>`. The
dashboard does the same with **Save as regression test** in the Regression Center or
on an experiment.

## Quality gates

```yaml
quality_gates:            # examples, not recommended values
  minimum_pass_rate: 0.9
  minimum_accuracy: 0.85      # mean of accuracy-category metrics
  minimum_faithfulness: 0.80
  minimum_relevance: 0.7
  minimum_metrics: {tool_selection: 1.0}
  maximum_latency_ms: 3000    # p95
  maximum_cost_per_100_cases: 2.00   # estimated
  maximum_errors: 0
  maximum_new_failures: 0     # needs --baseline
  block_on_critical_security_failure: true
  block_on_regression_severity: high
```

A gate that names a metric the run didn't compute **fails** rather than silently passing.

`evalforge run` evaluates the gates, stores the outcome on the experiment (used by
`latest-success`) and exits `1` on failure. `--json` prints a machine-readable
document; `-o result.json` also writes it to a file.

## GitHub Actions

See [`examples/ci/github-workflow.yml`](../examples/ci/github-workflow.yml) for a template
and [`.github/workflows/evalforge-gate.yml`](../.github/workflows/evalforge-gate.yml) for
a working demo that asserts a regressed prompt is blocked. Provider keys belong in
repository secrets, referenced by name from `evalforge.yaml`; EvalForge never prints
them (CLI output is redacted).
