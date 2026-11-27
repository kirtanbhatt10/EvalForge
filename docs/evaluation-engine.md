# Evaluation engine

## Score kinds

Every metric result carries a `kind`. Reports, the CLI and the dashboard always show it.

| Kind | Meaning |
|---|---|
| `deterministic` | Same output always gets the same score (exact match, regex, schema, ids). |
| `heuristic` | Deterministic *approximation* of a semantic property (lexical overlap). Useful signal, not ground truth. |
| `model` | An LLM judge's opinion. Recorded with the judge model and prompt version. Not ground truth. |
| `human` | A reviewer's verdict, which overrides the automated case status. |

## Evaluators

| Type | Kind | Notes |
|---|---|---|
| `exact_match` | deterministic | case-insensitive and whitespace-normalised by default |
| `contains` | deterministic | `value`, or the case's `expected_output` |
| `regex` | deterministic | `pattern`, `must_match: false` for "must not appear" |
| `json_schema` | deterministic | `schema`, or `metadata.json_schema`; tolerates ```json fences |
| `required_keywords` | deterministic | `keywords` or `metadata.required_keywords`; `mode: all/any` |
| `length` | deterministic | `min_length`/`max_length`, `unit: chars/words` |
| `not_empty` | deterministic | |
| `output_format` | deterministic | `json`, `json_object`, `json_array`, `number`, `bullet_list`, `single_line`, `no_markdown` |
| `semantic_similarity` | heuristic / model | TF cosine; `mode: judge` uses the judge |
| `answer_correctness` | heuristic / model | token F1 vs reference |
| `answer_relevance` | heuristic / model | share of question terms addressed |
| `hallucination` | heuristic / model | unsupported numbers/entities vs context + reference (*indicators* only) |
| `instruction_following` | heuristic / model | `metadata.must_include` / `must_not_include` |
| `faithfulness` | heuristic / model | RAG: share of answer sentences supported by context |
| `context_relevance` | heuristic / model | RAG |
| `context_precision` | heuristic | RAG: rank-weighted precision of relevant chunks |
| `context_recall` | heuristic | RAG: reference sentences covered by context |
| `retrieval_quality` | deterministic | RAG: recall@k, hit, MRR from `metadata.retrieved_ids`/`relevant_ids` |
| `judge` | model | `criterion` + versioned prompt (see below) |
| `custom` | any | sandboxed `file.py:function`, opt-in only (see below) |

Every evaluator accepts `name` and `threshold`. Case status is `fail` if any metric
fails, `needs_review` if any metric errored or is borderline, otherwise `pass`.
`skipped` metrics (missing reference, missing context) don't affect status.

## Judge framework

```yaml
judge_model: judge                      # a model configuration in the project
evaluators:
  - {type: judge, criterion: correctness, scale: [1, 5], threshold: 0.75}
```

- Built-in prompts: `correctness@1`, `answer_relevance@1`, `faithfulness@1`,
  `instruction_following@1`, `hallucination@1`, `context_relevance@1`. Requesting a
  version that doesn't exist fails fast. Supply `custom_template` for your own.
- The judge must answer with JSON `{score, reasoning, evidence}`. Scores are normalised to
  0-1; reasoning and evidence quotes are stored in `details`.
- Failures: transport errors retry with backoff, then the metric is `error`; unparsable
  output is `needs_review`; a score within ±0.1 of the threshold is `needs_review`.
- Judge cost is tracked separately (`judge_cost_usd`).

## Custom evaluators

**In your own code** (SDK): plain Python, in-process.

```python
from evalforge.metrics import evaluator

@evaluator(threshold=0.5)
def cites_policy(ctx):
    return {"score": 1.0 if "policy" in ctx.output.lower() else 0.0, "reason": "..."}
```

**From configuration**, which may come from a repository you don't control:

```yaml
evaluators:
  - {type: custom, target: evaluators/polite.py:score, timeout_s: 10, memory_mb: 256}
```

These are disabled unless you pass `--allow-custom-evaluators`, and the REST API never
accepts them. When enabled they run in a separate `python -I` process with an empty
environment (provider keys are not inherited), a scratch working directory, CPU/memory/
file-size/process rlimits and a wall-clock timeout. Network access is **not** blocked;
see [security-testing.md](security-testing.md#limitations).

## Runner behaviour

- `concurrency` bounds in-flight cases; cases are fed lazily to keep memory bounded.
- `timeout_s` per provider call; timeouts are retryable.
- Retries only for retryable errors (429, 5xx, 408, timeouts, connection errors), with
  exponential backoff + jitter and `Retry-After` honoured. 4xx errors fail immediately.
- A provider failure marks that **case** `error`; the experiment continues.
- `store_raw_io: false` keeps scores but stores no prompts or outputs.

## Reproducibility

Each experiment records dataset name/version/hash, the full model configuration snapshot,
provider type and base URL, evaluator specs and versions, run settings, EvalForge and
Python versions, and timestamps. `reproducibility` is `exact` when the provider is the
mock (or temperature 0 with a seed) and all evaluators are deterministic; otherwise
`best_effort`, because model outputs can vary between runs. `Reproduce` re-runs the
recorded snapshot, not the current configuration.
