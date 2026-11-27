# Privacy

- **Local first.** Local mode needs no account and stores everything in `.evalforge/`
  on your machine.
- **No telemetry.** EvalForge sends no analytics, usage data or crash reports anywhere.
- **Your data only goes where you configure it.** Prompts and test cases are sent only
  to the model providers (and judge models) you configure. Nothing is sent to an
  EvalForge-operated service; there isn't one.
- **Secrets by reference.** Provider keys stay in your environment; only variable names
  are stored. Logs, CLI output, API errors, traces and audit entries are redacted.

## What is stored

| Data | Where | Control |
|---|---|---|
| Datasets (all versions) | `test_cases` | delete datasets or projects |
| Per-case inputs, expected outputs and model outputs | `experiment_results` | `store_raw_io: false` per run or `EVALFORGE_STORE_RAW_IO=false` globally |
| Scores, metric reasons, latency, tokens, cost estimates | `metric_results`, `experiment_results` | kept by purges for trend history |
| Security findings with redacted observed output | `security_findings` | delete project |
| Agent traces (redacted) | `agent_traces`, `agent_spans` | delete project |
| Audit events | `audit_events` | redacted details |
| API keys | `api_keys` | SHA-256 hashes only |

## Retention and deletion

```bash
evalforge data purge --older-than-days 30          # clear stored prompts/outputs, keep scores
evalforge data delete-project my-project --yes     # permanently delete a project and all its data
```

`EVALFORGE_RETENTION_DAYS` documents your intended policy; run the purge command on a
schedule (cron or CI) to enforce it. Automatic in-server retention is on the roadmap.

## Limitations

- Model providers apply their own data policies to anything you send them.
- The dashboard keeps its API key in the browser's local storage on that device.
- Raw I/O is stored by default so failures can be investigated; turn it off for
  sensitive datasets.
