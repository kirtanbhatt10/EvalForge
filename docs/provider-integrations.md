# Provider integrations

The engine depends only on `Provider.complete(CompletionRequest) -> Completion`. Adapters
map provider errors to `ProviderError(retryable=...)` and report token usage. When a
provider doesn't return usage, tokens are estimated (~4 chars/token) and flagged.

| `type` | Endpoint | Key | Notes |
|---|---|---|---|
| `openai` | `{base_url or https://api.openai.com/v1}/chat/completions` | Bearer, `api_key_env` | Any OpenAI-compatible server (vLLM, LM Studio, LiteLLM, Together, Groq, ...). Key optional when `base_url` is set. |
| `anthropic` | `{base_url or https://api.anthropic.com}/v1/messages` | `x-api-key` | System messages go in `system`; `options.api_version` overrides `anthropic-version`. |
| `gemini` | `/v1beta/models/{model}:generateContent` | `x-goog-api-key` header (never in the URL) | System prompt → `systemInstruction`. |
| `ollama` | `{base_url or http://localhost:11434}/api/chat` | none | `stream: false`; `params.options` passes Ollama options. |
| `http` | `options.url` | optional, `options.auth_header` + `auth_scheme` | Your own endpoint. JSON body template with `{{prompt}}`, `{{system}}`, `{{model}}`, `{{messages}}`; `response_path` like `data.answer`; optional `usage_paths`. |
| `mock` | in-process | none | Deterministic rules, `system_match`, fault injection, `vulnerable`/`guarded` behaviours. |

## Configuration

```yaml
providers:
  - name: openai
    type: openai
    api_key_env: OPENAI_API_KEY
    timeout_s: 60
  - name: my-app
    type: http
    options:
      url: http://localhost:8080/chat
      body: {question: "{{prompt}}", history: "{{messages}}"}
      response_path: data.answer
```

`api_key_env` must be a variable **name**; EvalForge rejects values that look like keys.
Keys are read at request time and never persisted, returned or logged. `evalforge doctor`
and the dashboard only report whether each variable is set.

## Verification status

Every adapter has request/response tests against mocked HTTP endpoints
(`tests/test_providers.py`). **No live provider call was made while building this
release** (no credentials were available), so real-provider integration is NOT TESTED.
To check one yourself:

```bash
export OPENAI_API_KEY=...
evalforge init && # edit evalforge.yaml to add the provider and a model
evalforge run --model candidate
```

## Pricing

EvalForge ships **no** price table, because prices change and a stale table silently
gives wrong numbers. Set `pricing` on a model config, or a project-level
`pricing: {<model id>: {input_per_million, output_per_million}}`. Unpriced models
report $0. All costs are labelled as estimates.

## Network safety

Provider URLs must be http(s). Link-local/cloud-metadata addresses are always refused,
private networks can be refused with `EVALFORGE_PROVIDER_ALLOW_PRIVATE_NETWORKS=false`,
and redirects are not followed.

## Adding an adapter

```python
from evalforge.providers.base import Provider
from evalforge.providers.registry import register_provider

class MyProvider(Provider):
    type = "mine"
    async def complete(self, request): ...

register_provider("mine", MyProvider)
```
