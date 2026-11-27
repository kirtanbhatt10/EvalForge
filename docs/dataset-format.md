# Dataset format

Datasets are JSONL (one case per line) or JSON (a list, or `{"cases": [...]}`).

```json
{
  "id": "test_001",
  "input": {"prompt": "Explain what an API is."},
  "expected_output": "A suitable explanation of an API.",
  "context": [],
  "metadata": {"category": "general", "difficulty": "easy"},
  "tags": ["accuracy", "basic"]
}
```

| Field | Required | Notes |
|---|---|---|
| `id` | no | Unique within the dataset; generated as `case_00001`... when omitted. |
| `input` | yes | Any JSON object. A string is shorthand for `{"prompt": "..."}`. |
| `expected_output` | no | String, or any JSON value for custom evaluators. Never sent to the model. |
| `context` | no | Retrieved chunks for RAG cases. Available to templates as `{{context}}`. |
| `metadata` | no | Free-form. Some evaluators read keys from here (below). |
| `tags` | no | 1-64 characters each. Used for filtering and severity (`security`, `critical`, `safety` make new failures critical). |

Unknown top-level fields are rejected so typos don't silently disappear.

## Structured inputs

Inputs are not limited to a prompt:

- **Chat transcripts:** `{"messages": [{"role": "user", "content": "..."}, ...]}` is sent
  as-is (roles `user`, `assistant`, `system`, `tool`).
- **Templated fields:** with `prompt_template: "Translate to {{input.lang}}: {{input.text}}"`
  any field under `input` or `metadata` can be used. Missing fields make that case
  `error` with a clear message. `expected_output` cannot be referenced, so reference
  answers can't leak into prompts.
- **No template, no `prompt`:** the whole `input` object is sent as JSON.
- **Per-case system text:** `input.system` is appended to the model's system prompt.

## Metadata keys used by evaluators

| Key | Used by |
|---|---|
| `required_keywords` | `required_keywords` |
| `json_schema` | `json_schema` |
| `must_include`, `must_not_include` | `instruction_following` (heuristic mode) |
| `retrieved_ids`, `relevant_ids` | `retrieval_quality` |

## Validation and limits

Imports are parsed with a JSON parser only and validated with Pydantic. **Nothing is
evaluated or executed.** All problems are reported at once with line or record numbers:

```
Could not parse JSONL
  - line 2: invalid JSON (Expecting property name enclosed in double quotes at column 2)
```

Defaults: 50,000 cases per dataset (`EVALFORGE_MAX_DATASET_CASES`) and 256 KiB per case
(`EVALFORGE_MAX_CASE_BYTES`).

## Versioning

Every change creates an immutable version identified by a SHA-256 content hash.
Re-importing identical content does not create a new version. Experiments pin the exact
version they ran against.

```bash
evalforge dataset validate cases.jsonl
evalforge dataset import cases.jsonl --name support
evalforge dataset export support --version 1 -o support-v1.jsonl
```
