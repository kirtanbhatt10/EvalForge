# Architecture

EvalForge is a **modular monolith**: one Python package (`evalforge`) plus a React
dashboard. Boundaries are enforced by module layout, not by network hops, so any part can
later be split out without rewriting it.

```mermaid
flowchart TB
    subgraph Interfaces
      CLI[cli/] --> SDK
      SDK[sdk/ local + remote]
      API[server/ FastAPI routers]
      WEB[web/ React dashboard] -->|REST v1| API
    end
    SDK --> SVC
    API --> SVC
    subgraph Core
      SVC[services/<br/>business logic + persistence]
      ENG[engine/<br/>runner, prompt rendering, aggregation]
      EV[evaluators/<br/>deterministic, semantic, RAG, judge, custom]
      SEC[security/<br/>library, detectors, scanner]
      REG[regression/<br/>compare, gates]
      TR[tracing/<br/>models, recorder, analysis]
      PROV[providers/<br/>adapters, registry, pricing, netguard]
      DS[datasets/<br/>io + validation]
    end
    SVC --> ENG --> EV
    ENG --> PROV
    SVC --> SEC --> PROV
    SVC --> REG
    SVC --> TR
    SVC --> DS
    SVC --> STORE[(storage/<br/>SQLAlchemy 2 + Alembic<br/>SQLite / PostgreSQL)]
```

## Layers

| Layer | Responsibility | Depends on |
|---|---|---|
| `core/models.py` | Storage-independent Pydantic types shared by every layer (`TestCase`, `ModelConfig`, `CaseResult`, `ExperimentSummary`, ...). | nothing |
| `providers/` | One adapter per backend behind the `Provider.complete()` interface; error mapping (retryable vs not); outbound URL guard. | core |
| `evaluators/` | `Evaluator.evaluate(ctx) -> MetricScore`. Each declares `kind` and `version`. | core, providers (judge only) |
| `engine/` | `ExperimentRunner`: renders prompts, calls providers with timeout/retry, runs evaluators, streams `CaseResult`s. No database access. | core, providers, evaluators |
| `security/`, `regression/`, `tracing/` | Pure logic: scanning, comparison/gates, trace analysis. | core, providers |
| `services/` | Orchestration and persistence. The only layer that touches SQLAlchemy rows; converts rows to `core` types. | everything above, storage |
| `sdk/`, `cli/`, `server/` | Interfaces. They call services; none of them expose ORM objects. | services |

## Request flow: running an evaluation

1. `ExperimentService.prepare()` validates the project, dataset version, model config and
   evaluator specs, and writes an `Experiment` row (status `queued`) with a
   **reproducibility record**: dataset hash/version, full model config snapshot, provider
   type, evaluator specs and versions, run settings and software versions.
2. `ExperimentService.execute()` streams cases from the pinned dataset version into the
   runner. Results are persisted in batches of 25 while the run is in progress, so the
   progress the UI shows is real and partial results survive crashes.
3. When the runner finishes, the summary is recomputed from stored rows (not memory), and
   status becomes `completed`, `cancelled` or `failed`.

## Background execution

The API runs experiments and scans as asyncio tasks in-process (`server/jobs.py`) with a
concurrency semaphore and a bounded queue. This keeps single-node deployments free of a
broker. Job entry points are plain coroutines keyed by id, so a Redis-backed worker
can replace the in-process manager later without API changes. That worker is not
implemented yet.

## Data model

Every project-owned table carries `project_id`; the service layer always scopes queries
by it, and the API resolves accessible project ids from the caller's key before any
lookup. Main tables: `projects`, `provider_configurations`, `model_configurations`,
`datasets`, `dataset_versions` (immutable), `test_cases`, `experiments`,
`experiment_results`, `metric_results`, `security_scans`, `security_findings`,
`agent_traces`, `agent_spans`, `regression_cases`, `api_keys`, `audit_events`.
Indexes cover the common filters (results by experiment/status, experiments by project
and date, findings by scan/result, traces by project and start time).
