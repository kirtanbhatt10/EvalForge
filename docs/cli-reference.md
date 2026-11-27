# CLI reference

```
evalforge [--config PATH] [--home DIR] [--json] [--verbose] COMMAND
```

| Global option | Env var | Meaning |
|---|---|---|
| `--config, -c` | `EVALFORGE_CONFIG` | `evalforge.yaml` path (default: search upwards from cwd) |
| `--home` | `EVALFORGE_HOME` | local state directory (default `.evalforge`) |
| `--json` | | machine-readable JSON on stdout; messages go to stderr |
| `--verbose, -v` | | show tracebacks for unexpected errors |

Exit codes: **0** success · **1** a gate, regression or security threshold failed ·
**2** usage, configuration or dataset error · **3** runtime error.

## Setup

| Command | Description |
|---|---|
| `evalforge init [--project SLUG] [--force]` | Create `evalforge.yaml` and `datasets/example.jsonl` |
| `evalforge version` | Print version |
| `evalforge doctor` | Check Python, database, config and whether provider key variables are set |
| `evalforge demo [--dir DIR] [-s A..E]` | Run the offline demo scenarios |

## Projects and datasets

| Command | Description |
|---|---|
| `evalforge project create NAME [--slug] [--description] [--environment]` | Create a project |
| `evalforge project list` | List projects |
| `evalforge dataset validate FILE` | Validate without importing (exit 2 if invalid) |
| `evalforge dataset create FILE [-n NAME] [--kind]` | Create (or add a version to) a dataset |
| `evalforge dataset import FILE [-n NAME]` | Import a file as a new version |
| `evalforge dataset export NAME [-f jsonl\|json] [--version N] [-o FILE]` | Export |
| `evalforge dataset list` | List datasets |

## Evaluation

| Command | Description |
|---|---|
| `evalforge run [-p PROJECT] [-d NAME\|FILE] [-m MODEL] [-e TYPE ...] [--judge MODEL] [--concurrency N] [--baseline REF] [--gate/--no-gate] [--allow-custom-evaluators] [-o FILE]` | Run an evaluation; enforce `quality_gates` |
| `evalforge runs list [--status S] [--limit N]` | Recent runs with gate outcome |
| `evalforge runs inspect [REF] [--failures]` | Summary, reproducibility record, failing cases |
| `evalforge compare [--baseline REF] [--candidate REF] [--fail-on-regression/--no-fail]` | Regression report |

## Security

| Command | Description |
|---|---|
| `evalforge security suites` | List built-in suites |
| `evalforge security scan [-m MODEL] [-s SUITE ...] [--suite-file FILE] --i-am-authorized [--fail-on LEVEL] [--concurrency N]` | Run a scan; exit 1 on failures at/above `--fail-on` (default `critical`) |
| `evalforge security report [SCAN_ID] [--severity] [--result]` | Show findings |

## Regression suites and reports

| Command | Description |
|---|---|
| `evalforge regression save [-x REF] [-c CASE ...] [-s SUITE] [--baseline REF] [--reason]` | Save failing cases |
| `evalforge regression run [-s SUITE] [-m MODEL] [-e TYPE ...]` | Run a suite; exit 1 if any case fails |
| `evalforge regression list [-s SUITE]` | List saved cases |
| `evalforge report export [REF] [-f markdown\|json\|html] [--baseline REF] [-o FILE]` | Export a run or comparison report |

## Server and data

| Command | Description |
|---|---|
| `evalforge serve [--host] [--port] [--no-auth]` | REST API + dashboard. `--no-auth` only on localhost. |
| `evalforge apikey create NAME (--admin \| -p PROJECT ...)` | Create a key (shown once, stored hashed) |
| `evalforge apikey list` / `apikey revoke ID` | Manage keys |
| `evalforge data purge --older-than-days N [-p PROJECT]` | Delete stored prompts/outputs; keep scores |
| `evalforge data delete-project PROJECT --yes` | Permanently delete a project and its data |
