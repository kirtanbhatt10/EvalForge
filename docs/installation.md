# Installation

## Requirements

- Python 3.12 or newer
- Node.js 20+ (only to build or develop the dashboard)
- Optional: PostgreSQL 14+ for self-hosted deployments, Docker 24+

## From source (recommended until a PyPI release exists)

```bash
git clone https://github.com/kirtanbhatt10/EvalForge && cd EvalForge
python -m venv .venv && . .venv/bin/activate
pip install -e ".[server]"          # add ,postgres for PostgreSQL, ,dev for tests/linters
evalforge doctor
```

Or install directly from GitHub:

```bash
pip install "evalforge[server] @ git+https://github.com/kirtanbhatt10/EvalForge"
```

Extras:

| Extra | Adds |
|---|---|
| *(none)* | SDK, CLI, evaluation engine, SQLite storage |
| `server` | FastAPI + Uvicorn for `evalforge serve` |
| `postgres` | psycopg 3 driver |
| `dev` | everything above plus pytest, ruff, mypy, respx |

## Dashboard

The API serves the dashboard from `web/dist` (in a source checkout) or from the
packaged `evalforge/server/static` (in the Docker image). Build it once:

```bash
cd web && npm ci && npm run build
```

## Verify

```bash
evalforge doctor        # Python, database, config and provider credentials
evalforge demo          # end-to-end offline run of demo scenarios A-E
```
