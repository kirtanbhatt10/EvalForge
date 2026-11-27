# REST API reference

Base path `/api/v1`. Interactive docs at `/api/docs`; the OpenAPI schema is at
`/api/openapi.json`.

## Authentication

```
Authorization: Bearer efk_...        (or)        X-API-Key: efk_...
```

Keys come from `evalforge apikey create` or `POST /api/v1/api-keys` (admin), or use
`EVALFORGE_ADMIN_API_KEY`. Project-scoped keys see only their projects; other projects'
resources return `404`. `GET /health` is public.

## Conventions

- **Errors:** `{"error": {"type": "...", "message": "...", "details": [...]}}`. Status
  codes: 400 invalid configuration, 401 unauthenticated, 403 forbidden, 404 not found,
  409 conflict (including a full job queue), 413 body too large, 422 validation or
  invalid dataset, 429 rate limited (with `Retry-After`), 500 internal (no internals
  leaked).
- **Pagination:** `?offset=&limit=` (max 200) → `{"items", "total", "offset", "limit"}`.
- **Long-running work** (`/evaluations/run`, `/arena/run`, `/security/scans`,
  `/regressions/run`, retries, reproductions) returns `202` with the created resource;
  poll it for `status` and `completed_cases`/`total_cases`.

## Example

```bash
curl -s -X POST localhost:8000/api/v1/evaluations/run \
  -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" \
  -d '{"project_id": "my-ai-app", "dataset": "support", "model": "candidate",
       "evaluators": [{"type": "contains"}, {"type": "answer_relevance"}],
       "quality_gates": {"minimum_pass_rate": 0.9}}'
```

Custom-code evaluators are rejected by the API (`400`).

## Endpoints

| Area | Method | Path | Summary |
|---|---|---|---|
| meta | `GET` | `/api/v1/analytics/costs` | Costs |
| meta | `GET` | `/api/v1/api-keys` | List Keys |
| meta | `POST` | `/api/v1/api-keys` | Create Key |
| meta | `DELETE` | `/api/v1/api-keys/{key_id}` | Revoke Key |
| meta | `GET` | `/api/v1/audit` | Audit |
| meta | `POST` | `/api/v1/demo/seed` | Seed Demo |
| meta | `GET` | `/api/v1/health` | Health |
| meta | `GET` | `/api/v1/meta` | Meta |
| meta | `GET` | `/api/v1/overview` | Overview |
| meta | `GET` | `/api/v1/settings` | Settings View |
| projects | `GET` | `/api/v1/projects` | List Projects |
| projects | `POST` | `/api/v1/projects` | Create Project |
| projects | `DELETE` | `/api/v1/projects/{project_id}` | Delete Project |
| projects | `GET` | `/api/v1/projects/{project_id}` | Get Project |
| projects | `PATCH` | `/api/v1/projects/{project_id}` | Update Project |
| projects | `DELETE` | `/api/v1/projects/{project_id}/models/{name}` | Delete Model |
| projects | `PUT` | `/api/v1/projects/{project_id}/models/{name}` | Upsert Model |
| projects | `DELETE` | `/api/v1/projects/{project_id}/providers/{name}` | Delete Provider |
| projects | `PUT` | `/api/v1/projects/{project_id}/providers/{name}` | Upsert Provider |
| datasets | `GET` | `/api/v1/datasets` | List Datasets |
| datasets | `POST` | `/api/v1/datasets` | Create Dataset |
| datasets | `DELETE` | `/api/v1/datasets/{dataset_id}` | Delete Dataset |
| datasets | `GET` | `/api/v1/datasets/{dataset_id}` | Get Dataset |
| datasets | `GET` | `/api/v1/datasets/{dataset_id}/cases` | List Cases |
| datasets | `POST` | `/api/v1/datasets/{dataset_id}/duplicate` | Duplicate |
| datasets | `GET` | `/api/v1/datasets/{dataset_id}/export` | Export |
| datasets | `POST` | `/api/v1/datasets/{dataset_id}/import` | Import Version |
| datasets | `GET` | `/api/v1/datasets/{dataset_id}/versions` | List Versions |
| datasets | `POST` | `/api/v1/datasets/{dataset_id}/versions` | Add Version |
| experiments | `POST` | `/api/v1/arena/run` | Run Arena |
| experiments | `GET` | `/api/v1/arena/{group_id}` | Arena Group |
| experiments | `GET` | `/api/v1/arena/{group_id}/cases` | Arena Cases |
| experiments | `POST` | `/api/v1/compare` | Compare |
| experiments | `POST` | `/api/v1/compare/export` | Compare Export |
| experiments | `POST` | `/api/v1/evaluations/run` | Run Evaluation |
| experiments | `GET` | `/api/v1/experiments` | List Experiments |
| experiments | `DELETE` | `/api/v1/experiments/{experiment_id}` | Delete Experiment |
| experiments | `GET` | `/api/v1/experiments/{experiment_id}` | Get Experiment |
| experiments | `POST` | `/api/v1/experiments/{experiment_id}/cancel` | Cancel |
| experiments | `GET` | `/api/v1/experiments/{experiment_id}/export` | Export Experiment |
| experiments | `POST` | `/api/v1/experiments/{experiment_id}/reproduce` | Reproduce |
| experiments | `GET` | `/api/v1/experiments/{experiment_id}/results` | Experiment Results |
| experiments | `POST` | `/api/v1/experiments/{experiment_id}/results/{case_id}/review` | Review |
| experiments | `POST` | `/api/v1/experiments/{experiment_id}/retry-failed` | Retry Failed |
| experiments | `POST` | `/api/v1/regressions/compare` | Regressions Compare |
| experiments | `GET` | `/api/v1/reports` | Reports Index |
| security | `GET` | `/api/v1/security/findings` | Findings |
| security | `GET` | `/api/v1/security/scans` | List Scans |
| security | `POST` | `/api/v1/security/scans` | Start Scan |
| security | `GET` | `/api/v1/security/scans/{scan_id}` | Get Scan |
| security | `GET` | `/api/v1/security/suites` | Suites |
| traces | `GET` | `/api/v1/traces` | List Traces |
| traces | `POST` | `/api/v1/traces` | Ingest |
| traces | `GET` | `/api/v1/traces/{trace_id}` | Get Trace |
| traces | `POST` | `/api/v1/traces/{trace_id}/analyze` | Analyze |
| traces | `GET` | `/api/v1/traces/{trace_id}/export` | Export |
| regressions | `GET` | `/api/v1/regressions` | List Cases |
| regressions | `POST` | `/api/v1/regressions` | Save |
| regressions | `POST` | `/api/v1/regressions/run` | Run Suite |
| regressions | `DELETE` | `/api/v1/regressions/{suite}/{case_id}` | Delete Case |

_60 operations, generated from the OpenAPI schema._
