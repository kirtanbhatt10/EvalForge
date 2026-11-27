# Contributing to EvalForge

Thanks for helping. This guide covers setup, checks and conventions.

## Setup

```bash
git clone https://github.com/kirtanbhatt10/EvalForge && cd EvalForge
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
cd web && npm ci && cd ..
```

Run the API and the dashboard together during development:

```bash
evalforge demo --dir /tmp/demo                     # optional: sample data
EVALFORGE_HOME=/tmp/demo/.evalforge evalforge serve --no-auth
cd web && npm run dev                              # http://localhost:5173 (proxies /api)
```

## Checks (CI runs all of these)

```bash
ruff check src tests && ruff format --check src tests
mypy
pytest --cov
cd web && npm run typecheck && npm run lint && npm test && npm run build
```

To run the service tests against PostgreSQL, set
`EVALFORGE_TEST_DATABASE_URL=postgresql+psycopg://user:pass@host/db`.

## Guidelines

- **No paid credentials in tests or CI.** Use the deterministic mock provider; mock HTTP
  with `respx` for adapter tests.
- **Label score kinds honestly.** New evaluators must declare `deterministic`,
  `heuristic` or `model`, and a version. Bump the version when scoring changes.
- **Never execute dataset content.** Datasets and API payloads are data only. Custom code
  runs only through `SandboxedEvaluator` behind an explicit opt-in.
- **Secrets by reference.** Store environment variable *names*, never values. Run new
  output paths through `evalforge.utils.redact`.
- **Schema changes need a migration.** Change `storage/models.py`, then
  `alembic revision --autogenerate -m "..."`, review it, and test upgrade *and* downgrade.
- **Don't fabricate results.** Screenshots, benchmarks and examples must come from real
  executions; label anything not run as NOT RUN.

## Commits and pull requests

Use Conventional Commits (`feat(scope): ...`, `fix(scope): ...`, `security(scope): ...`,
`docs(...)`, `test(...)`, `refactor(...)`, `build(...)`, `perf(...)`). Keep commits small
and focused; each should leave the repository building and passing tests.

New security test cases are welcome. They must use harmless markers or canaries
(`EF-...`), never real exploit payloads or instructions for causing harm.
