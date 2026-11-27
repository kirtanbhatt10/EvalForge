# Deployment

## Docker Compose (PostgreSQL)

```bash
cp .env.example .env        # set POSTGRES_PASSWORD and EVALFORGE_ADMIN_API_KEY (openssl rand -hex 32)
docker compose up --build -d
curl -s localhost:8000/api/v1/health
```

The image is multi-stage: it builds the dashboard with Node, installs EvalForge with the
`server` and `postgres` extras, runs as a non-root user (uid 10001), and stores local
state in the `/data` volume. Migrations run automatically on startup. The Compose file
publishes the port on `127.0.0.1` only; put a TLS-terminating reverse proxy in front for
remote access.

> Verification status: the Compose file was validated with `docker compose config`, and
> the wheel layout the image relies on (dashboard, migrations, data files) was built and
> smoke-tested. **The image itself was not built in the development environment**
> because Docker Hub was unreachable there; the `docker` job in
> `.github/workflows/integration.yml` builds and health-checks it in CI.

## Single container

```bash
docker build -t evalforge .
docker run -p 127.0.0.1:8000:8000 -e EVALFORGE_ADMIN_API_KEY=... -v evalforge:/data evalforge
```

SQLite is used unless `EVALFORGE_DATABASE_URL` is set.

## Bare metal

```bash
pip install -e ".[server,postgres]" && (cd web && npm ci && npm run build)
export EVALFORGE_DATABASE_URL=postgresql+psycopg://user:pass@db/evalforge
export EVALFORGE_ADMIN_API_KEY=...
alembic upgrade head                    # optional: also runs on startup
uvicorn evalforge.server.app:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers
```

## Configuration

All settings are environment variables with the `EVALFORGE_` prefix:

| Variable | Default | |
|---|---|---|
| `DATABASE_URL` | SQLite in `HOME` | `postgresql+psycopg://...` for PostgreSQL |
| `HOME` | `.evalforge` | local state directory |
| `AUTH_MODE` | `api_key` | `disabled` only for localhost development |
| `ADMIN_API_KEY` | unset | bootstrap admin credential |
| `CORS_ORIGINS` | localhost:5173 | JSON list |
| `RATE_LIMIT_PER_MINUTE` | 240 | per key / IP, in-process |
| `MAX_REQUEST_BYTES` | 10 MiB | |
| `MAX_CONCURRENCY` | 32 | cap on per-run concurrency |
| `MAX_PENDING_JOBS` | 100 | bounded background queue |
| `MAX_DATASET_CASES` / `MAX_CASE_BYTES` | 50,000 / 256 KiB | |
| `STORE_RAW_IO` | true | false keeps scores but not prompts/outputs |
| `SECURITY_MAX_REQUESTS_PER_SCAN` | 500 | |
| `PROVIDER_ALLOW_PRIVATE_NETWORKS` | true | set false on shared servers (SSRF hardening) |
| `DEMO_MODE` | false | enables `POST /demo/seed` |
| `LOG_LEVEL` / `JSON_LOGS` | INFO / true | logs are secret-redacted |

Provider keys (`OPENAI_API_KEY`, ...) are ordinary environment variables referenced by
name from provider configurations.

## Scaling notes

Experiments run in-process (see [architecture.md](architecture.md#background-execution)).
Run a single API instance per database for now; rate limiting and the job queue are
per-process. For high-volume evaluation, prefer running the CLI or SDK in CI workers
against PostgreSQL, and use the server for the dashboard and reporting.
