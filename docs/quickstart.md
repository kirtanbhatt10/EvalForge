# Quick start

Everything here runs offline with the deterministic **mock** provider. No API keys needed.

## 1. Try the demo

```bash
evalforge demo --dir evalforge-demo
```

The demo really executes five scenarios against mock models and prints what happened:

| | Scenario | What you should see |
|---|---|---|
| A | Model comparison | `support-v1` vs `budget` on the same dataset version: pass rate, p95 latency and (fictional) estimated cost. |
| B | Prompt regression | Prompt v2 ("be extremely brief") breaks 3 cases; one leaks another customer's data, so severity is **critical**. |
| C | Security evaluation | The deliberately vulnerable mock fails most of the 20 Security Lab tests; the guarded mock fails none. |
| D | Regression recovery | Failures from B are saved as a regression suite; it fails on v2 and passes on the fixed v3 prompt. |
| E | CI quality gate | `minimum_pass_rate: 0.9` blocks the v2 candidate (exit code 1 in CI). |

Explore the results:

```bash
cd evalforge-demo
evalforge runs list
evalforge runs inspect latest --failures
evalforge compare --baseline previous --candidate latest --no-fail
EVALFORGE_HOME=.evalforge evalforge serve --no-auth   # open http://127.0.0.1:8000
```

## 2. Start your own project

```bash
mkdir my-evals && cd my-evals
evalforge init --project support-bot
evalforge run
```

`evalforge init` writes `evalforge.yaml` (mock provider, two example cases, three
evaluators, an example gate) and `datasets/example.jsonl`.

## 3. Point it at a real model

```yaml
providers:
  - name: openai
    type: openai
    api_key_env: OPENAI_API_KEY        # the variable's NAME; export the key in your shell
models:
  - name: candidate
    provider: openai
    model: gpt-4o-mini
    system_prompt: "You are a helpful support assistant."
    temperature: 0
    pricing: {input_per_million: 0.15, output_per_million: 0.6}   # your own, for estimates
default_model: candidate
```

```bash
export OPENAI_API_KEY=...
evalforge doctor
evalforge run --dataset datasets/support.jsonl
```

## 4. Gate it in CI

Add `quality_gates` to `evalforge.yaml` and call `evalforge run` in your pipeline; it exits
`1` when a gate fails. See [regression-testing.md](regression-testing.md).
