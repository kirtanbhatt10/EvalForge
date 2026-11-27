# Python SDK

```python
from evalforge import EvalForge
forge = EvalForge(project="my-ai-app")                      # local mode
forge = EvalForge(project="my-ai-app", api_key="efk_...",  # remote mode
                  base_url="https://evalforge.internal")
```

`EvalForge(...)` returns a `LocalEvalForge` (in-process, SQLite under `.evalforge/` or
`database_url=...`) or a `RemoteEvalForge` (REST client). `base_url` falls back to
`EVALFORGE_API_URL` and `api_key` to `EVALFORGE_API_KEY`. Local mode needs no account
and makes no network calls except to the model providers you configure.

## Local mode

| Method | Description |
|---|---|
| `add_provider(name, type, *, base_url=None, api_key_env=None, timeout_s=60, options={})` | Register or update a provider |
| `add_model(name, provider, model, **config)` | Register a model configuration (`system_prompt`, `prompt_template`, `temperature`, `max_tokens`, `seed`, `params`, `pricing`, `prompt_version`) |
| `models()` / `info()` | Inspect configuration |
| `create_dataset(name, cases=None, *, path=None, description="", kind="general")` | Create, or add a version if it exists |
| `datasets()` / `dataset_versions(name)` / `dataset_cases(name, version=None)` / `export_dataset(name, fmt)` | Dataset access |
| `evaluate(dataset, model, evaluators, *, judge=None, settings=None, name=None, dataset_version=None, case_ids=None, allow_custom_code=False)` | Run an evaluation, return `ExperimentRun` |
| `arena(dataset, models, evaluators, **kw)` | Same pinned dataset version for every model |
| `experiment(ref="latest")` | Handle to an existing run (`latest`, `previous`, `latest-success`, id) |
| `compare(baseline="previous", candidate="latest", thresholds=None)` | `RegressionReport` |
| `security_scan(model, suites=None, *, authorized=False, custom_suites=None)` | `(scan_id, SecuritySummary)`; raises unless `authorized=True` |
| `save_regressions(experiment="latest", *, case_ids=None, suite="default", baseline=None)` | Save failures as regression tests |
| `run_regression_suite(model, suite="default", evaluators=...)` | Run a saved suite |
| `tracer()` | A `Tracer` whose traces are stored in the project |
| `export_report(ref, fmt)` / `export_comparison(report, fmt)` | `markdown`, `json` or `html` |
| `close()` | Release database connections (also via `with LocalEvalForge(...) as forge:`) |

Every blocking method has an `a`-prefixed async twin (`aevaluate`, `aarena`,
`asecurity_scan`, `arun_regression_suite`). Calling a blocking method inside a running
event loop (e.g. Jupyter) raises a clear error pointing to the async variant.

`ExperimentRun` exposes `id`, `status`, `summary()` (an `ExperimentSummary` that prints
as a readable table), `results(status=None)`, `failures()`, `check(gates)` and
`export(fmt)`.

## Evaluators

Pass instances from `evalforge.metrics`, declarative dicts (`{"type": "regex",
"pattern": "..."}`) or type names (`"not_empty"`):

```python
from evalforge.metrics import ExactMatch, JSONSchemaValid, Faithfulness, JudgeEvaluator, evaluator

@evaluator(threshold=0.5)
def concise(ctx):              # ctx.case, ctx.output, ctx.completion
    return len(ctx.output) < 400

forge.evaluate("rag", "candidate", [Faithfulness(), JudgeEvaluator("correctness"), concise],
               judge="judge-model")
```

## Configuration files

```python
from evalforge.sdk.config import load_config
forge = LocalEvalForge.from_config(load_config("evalforge.yaml"))
```

## Remote mode

`RemoteEvalForge` supports `create_dataset`, `evaluate(..., wait=True)`, `compare`
and `record_trace`. In-process Python evaluators are local-only; declarative evaluators
are sent as specs.

## Errors

All errors derive from `evalforge.EvalForgeError`: `ConfigurationError`,
`NotFoundError`, `ConflictError`, `AuthorizationError`,
`SecurityScanNotAuthorizedError`, `DatasetValidationError` (with `.errors`),
`ProviderError` (with `.retryable`, `.status_code`), `ProviderTimeoutError`,
`RateLimitError`, `EvaluatorError`.
