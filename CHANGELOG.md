# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/).

## [0.1.0] - 2026-11-27

### Added
- Evaluation engine: 19 evaluators (deterministic, heuristic, RAG, LLM-as-a-judge with
  versioned prompts), sandboxed custom evaluators, runner with bounded concurrency,
  timeouts, retries, cancellation and reproducibility records.
- Provider adapters: OpenAI-compatible, Anthropic, Gemini, Ollama, custom HTTP and a
  deterministic mock.
- Versioned datasets with JSON/JSONL import, validation and export.
- Model Arena, regression engine with per-case severity classification, saved
  regression suites and CI quality gates.
- AI Security Lab with 7 suites / 20 controlled tests and an authorization gate.
- Agent tracing SDK, trace analysis and Agent Inspector.
- Python SDK (local and remote modes), `evalforge` CLI, FastAPI REST API, React dashboard.
- SQLite and PostgreSQL support with Alembic migrations.
- Docker image, Compose stack, GitHub Actions workflows and a reproducible demo (A-E).

### Security
- API key auth with hashed keys and project scoping, rate limiting, body size limits,
  security headers, SSRF guard for provider URLs, secret redaction, bounded job queue.
