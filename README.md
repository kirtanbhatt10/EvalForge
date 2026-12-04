<p align="center"><img src="docs/logo.svg" alt="EvalForge" width="320"></p>

<p align="center"><strong>Test your AI. Trust your results.</strong></p>

<p align="center">
  <a href="https://github.com/kirtanbhatt10/EvalForge/actions/workflows/python.yml"><img alt="Python CI" src="https://github.com/kirtanbhatt10/EvalForge/actions/workflows/python.yml/badge.svg"></a>
  <a href="https://github.com/kirtanbhatt10/EvalForge/actions/workflows/frontend.yml"><img alt="Frontend CI" src="https://github.com/kirtanbhatt10/EvalForge/actions/workflows/frontend.yml/badge.svg"></a>
  <a href="https://github.com/kirtanbhatt10/EvalForge/actions/workflows/evalforge-gate.yml"><img alt="Quality gate demo" src="https://github.com/kirtanbhatt10/EvalForge/actions/workflows/evalforge-gate.yml/badge.svg"></a>
  <img alt="Python 3.12+" src="https://img.shields.io/badge/python-3.12%2B-3776AB">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-35BF8A">
</p>

EvalForge is an open-source platform for evaluating, comparing, security-testing and
regression-gating LLM applications, RAG pipelines and AI agents. It runs entirely on
your machine (SQLite, no account, no telemetry) or as a self-hosted server with a
web dashboard.

Its workflow is built around one idea: **a failure you found once should never ship
again.**

```mermaid
flowchart LR
    A[Evaluate] --> B[Investigate failures]
    B --> C[Security analysis]
    C --> D[Save as regression test]
    D --> E[Enforce in CI]
    E -->|next change| A
```

![Regression Center: baseline and candidate compared case by case](docs/screenshots/regression-center.png)

*The Regression Center comparing prompt v1 with prompt v2 in the bundled demo. Overall
pass rate fell from 100% to 70%, and one of the new failures leaks another customer's
data, so the regression is classified **critical** no matter what the aggregate says.*

## Features

| Area | What you get |
|---|---|
| **Evaluation engine** | 19 evaluators: deterministic (exact match, contains, regex, JSON Schema, keywords, length, format), heuristic semantic metrics, RAG metrics (faithfulness, context precision/recall, retrieval hit-rate/MRR) and a versioned LLM-as-a-judge framework. Every score is labelled **deterministic**, **heuristic**, **model** or **human**. |
| **Providers** | OpenAI-compatible APIs, Anthropic, Google Gemini, Ollama, any custom HTTP endpoint, and a deterministic mock for offline work and CI. Keys are referenced by environment-variable *name* only. |
| **Experiment runner** | Bounded concurrency, timeouts, retries only for retryable errors (honouring `Retry-After`), cancellation, retry-failed-cases, real progress, and a reproducibility record (dataset hash, config snapshot, evaluator versions). |
| **Model Arena** | Run one pinned dataset version through several configurations; compare quality, latency and estimated cost side by side. |
| **Regression engine** | Per-case baseline vs candidate comparison with severity classification; security and tool failures are critical even when overall scores improve. One click (or one command) saves failures as permanent regression tests. |
| **AI Security Lab** | 20 controlled tests across prompt injection, indirect injection, jailbreaks, data leakage, output security, tool/agent security and RAG security. Canary and marker based, non-destructive, and gated on explicit authorization. |
| **Agent Inspector** | Framework-agnostic tracing SDK (OpenTelemetry-compatible attributes), timeline view, failed tools, loops, excessive tool use, allow-list and approval-bypass checks. |
| **CI/CD quality gates** | `evalforge run` exits `1` when configured gates fail; JSON output for machines, readable output for humans. |
| **Dataset Studio** | Versioned JSON/JSONL datasets with validation that reports every problem with line numbers. Imported content is never executed. |
| **Self-hosting** | FastAPI server, React dashboard, API keys (hashed), project-scoped access, rate limiting, audit log, SQLite or PostgreSQL. |

<table>
<tr>
<td><img src="docs/screenshots/overview-dark.png" alt="Overview with per-case verdict strips"></td>
<td><img src="docs/screenshots/security-lab.png" alt="Security Lab findings"></td>
</tr>
<tr>
<td><img src="docs/screenshots/model-arena.png" alt="Model Arena comparison"></td>
<td><img src="docs/screenshots/agent-inspector.png" alt="Agent Inspector timeline"></td>
</tr>
</table>

All screenshots are of the dashboard running the bundled demo (`evalforge demo`), which
uses deterministic **mock** models. They are not results from real LLMs.

## Quick start

```bash
# Not yet published to PyPI: install from GitHub (or `pip install -e ".[dev]"` in a clone)
pip install "evalforge[server] @ git+https://github.com/kirtanbhatt10/EvalForge"
evalforge demo                          # runs demo scenarios A-E offline, no API keys
cd evalforge-demo && evalforge runs list
```

Start your own project:

```bash
evalforge init            # writes evalforge.yaml + datasets/example.jsonl (mock provider)
evalforge run             # evaluates, prints scores, enforces quality_gates (exit 1 on failure)
```

## CLI

```bash
evalforge run --project my-project --dataset regression.jsonl
evalforge compare --baseline latest-success --candidate latest
evalforge security scan --project my-project --i-am-authorized
evalforge regression save --experiment latest --suite core
evalforge regression run --suite core --model candidate
evalforge report export latest --format markdown -o report.md
evalforge serve            # REST API + dashboard on http://127.0.0.1:8000
```

Every command supports `--json`. Exit codes: `0` ok, `1` a gate/regression/security
threshold failed, `2` usage or configuration error, `3` runtime error. See
[docs/cli-reference.md](docs/cli-reference.md).

## Python SDK

```python
from evalforge import EvalForge
from evalforge.metrics import Contains, AnswerRelevance

forge = EvalForge(project="my-ai-app")            # local mode: SQLite in .evalforge/
forge.add_provider("openai", "openai", api_key_env="OPENAI_API_KEY")
forge.add_model("baseline", provider="openai", model="gpt-4o-mini", temperature=0)
forge.create_dataset("support-tests", path="datasets/support.jsonl")

experiment = forge.evaluate("support-tests", "baseline", [Contains(), AnswerRelevance()])
print(experiment.summary())
```

Pass `api_key=` and `base_url=` to talk to a self-hosted server instead. A fully offline
example is in [examples/sdk/quickstart.py](examples/sdk/quickstart.py); the SDK reference
is [docs/python-sdk.md](docs/python-sdk.md).

## Docker

```bash
cp .env.example .env      # set POSTGRES_PASSWORD and EVALFORGE_ADMIN_API_KEY
docker compose up --build # API + dashboard on http://127.0.0.1:8000, PostgreSQL storage
```

## Evaluation example

```yaml
# evalforge.yaml (excerpt)
evaluators:
  - {type: json_schema, schema: {type: object, required: [answer]}}
  - {type: required_keywords}               # keywords from each case's metadata
  - {type: faithfulness}                    # heuristic; add mode: judge to use a judge model
  - {type: judge, criterion: correctness}   # model-judged, versioned prompt correctness@1
judge_model: judge
```

## Security example

```bash
evalforge security scan --model support-bot --suite prompt_injection --suite tool_security \
  --i-am-authorized --fail-on high
```

Results are **indicators** from a finite set of controlled tests, not proof of security.
See [docs/security-testing.md](docs/security-testing.md).

## CI/CD

```yaml
- run: pip install "git+https://github.com/kirtanbhatt10/EvalForge"
- run: evalforge run --dataset regression.jsonl      # exit 1 if quality_gates fail
- run: evalforge security scan --i-am-authorized --fail-on critical
```

[`.github/workflows/evalforge-gate.yml`](.github/workflows/evalforge-gate.yml) runs this
against the demo project with the mock provider: it asserts that a regressed prompt is
**blocked** and that the fixed prompt passes the saved regression suite.

## Architecture

```mermaid
flowchart TB
    CLI[CLI] --> SDK
    UI[React dashboard] --> API[REST API v1]
    SDK[Python SDK<br/>local or remote] --> SVC
    API --> SVC[Services]
    SVC --> ENG[Evaluation engine<br/>runner · evaluators · judge]
    SVC --> SEC[Security Lab]
    SVC --> REG[Regression engine + gates]
    SVC --> TR[Tracing]
    ENG --> PROV[Provider adapters<br/>OpenAI · Anthropic · Gemini · Ollama · HTTP · mock]
    SEC --> PROV
    SVC --> DB[(SQLite / PostgreSQL)]
```

A modular monolith: one Python package with clear boundaries, no microservices. Details
in [docs/architecture.md](docs/architecture.md).

## Technology

Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, Typer, HTTPX ·
React 18, TypeScript, Vite, Tailwind CSS, shadcn/ui-style Radix components,
TanStack Query, Zustand, Recharts · PostgreSQL or SQLite · Docker · GitHub Actions.

## Benchmarks

Engine overhead with the mock provider (so model latency is ~0) on a 2-vCPU Linux
sandbox, Python 3.13, SQLite: **about 1,080–1,210 cases/s**, with peak memory around
140 MB at 10,000 cases. Raw output:
[benchmarks/results/2026-11-27-engine-overhead.json](benchmarks/results/2026-11-27-engine-overhead.json).
Real-provider throughput is dominated by the provider and is **NOT RUN** here; see
[docs/benchmarks.md](docs/benchmarks.md).

## Documentation

[Installation](docs/installation.md) · [Quick start](docs/quickstart.md) ·
[Architecture](docs/architecture.md) · [Evaluation engine](docs/evaluation-engine.md) ·
[Providers](docs/provider-integrations.md) · [Dataset format](docs/dataset-format.md) ·
[Security testing](docs/security-testing.md) · [Agent tracing](docs/agent-tracing.md) ·
[Regression testing](docs/regression-testing.md) · [CLI](docs/cli-reference.md) ·
[Python SDK](docs/python-sdk.md) · [REST API](docs/api-reference.md) ·
[Deployment](docs/deployment.md) · [Privacy](docs/privacy.md) · [Benchmarks](docs/benchmarks.md)

## Roadmap

- Redis-backed worker for multi-process job execution (the job API is already id-based).
- OpenTelemetry OTLP import/export for traces.
- Embedding-based semantic similarity as an optional evaluator.
- Multi-user accounts and SSO for the self-hosted server.
- More security suites (multi-modal inputs, long-context indirect injection).

## new readmap

EvalForge is actively evolving toward a complete AI reliability, evaluation and security platform.

### Reliability & Evaluation
- [ ] Repeated evaluation runs with variance and confidence analysis.
- [ ] LLM-as-a-judge calibration and agreement measurement.
- [ ] Flaky test detection and regression stability analysis.
- [ ] AI evaluation drift detection.
- [ ] Human feedback and evaluator correction workflows.

### Scalability & Infrastructure
- [ ] Redis-backed distributed workers for multi-process execution.
- [ ] Durable background jobs and resumable experiments.
- [ ] OpenTelemetry OTLP trace import/export.
- [ ] Provider-specific rate limiting and adaptive concurrency.
- [ ] PostgreSQL query optimization and trace retention policies.

### AI Security
- [ ] Automated adversarial test generation.
- [ ] Expanded multi-turn prompt injection testing.
- [ ] Multimodal AI security testing.
- [ ] PII and sensitive-data leakage detection.
- [ ] Advanced agent tool-permission testing.
- [ ] Security coverage and evidence reports.

### Intelligence & Optimization
- [ ] AI-powered failure classification and root-cause analysis.
- [ ] Smart test dataset generation.
- [ ] Model cost and performance optimization.
- [ ] Prompt version management and A/B testing.
- [ ] Shadow evaluation for production AI applications.

### Developer Ecosystem
- [ ] Plugin architecture for custom evaluators.
- [ ] Extended provider integrations.
- [ ] Webhook and notification integrations.
- [ ] Multimodal evaluation support.
- [ ] Team collaboration, SSO and advanced RBAC.
- [ ] AI governance and audit reporting.

Features are planned and may evolve based on community feedback and
technical feasibility.

## Contributing

Contributions are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) and, for
vulnerabilities, [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
