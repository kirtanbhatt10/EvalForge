# Security policy

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Use GitHub's private
vulnerability reporting ("Report a vulnerability" on the repository's Security tab).
Include affected version/commit, reproduction steps and impact. You should get an
acknowledgement within 5 working days.

## Supported versions

Only the latest release on `main` receives security fixes while the project is pre-1.0.

## Security model (summary)

| Area | Control |
|---|---|
| API auth | API keys (`efk_…`, 256-bit random, stored as SHA-256 hashes) or `EVALFORGE_ADMIN_API_KEY`; constant-time comparison. `auth_mode=disabled` only via `evalforge serve --no-auth`, which refuses non-localhost binds. |
| Authorization | Keys are scoped to `admin` or specific projects. Resources in other projects return 404 so their existence is not revealed. |
| Abuse limits | Token-bucket rate limiting, request body limit (Content-Length and streamed bytes), bounded job queue, capped security-scan requests, bounded concurrency. |
| Headers | CSP (`script-src 'self'`, `frame-ancestors 'none'`), `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`. CORS is an explicit allow-list without credentials. |
| Secrets | Provider keys are referenced by environment-variable name; values are never stored, returned or logged. Logs, API errors, CLI output, traces and audit entries pass through secret redaction. |
| Outbound requests (SSRF) | Provider URLs must be http(s); link-local and cloud-metadata addresses are always blocked; private networks can be blocked with `EVALFORGE_PROVIDER_ALLOW_PRIVATE_NETWORKS=false`. Redirects are not followed. |
| Untrusted data | Datasets, traces and API payloads are validated and treated strictly as data. They can never define or trigger code execution. |
| Custom evaluators | Off by default. When enabled (CLI `--allow-custom-evaluators` only, never via the API) they run in a separate isolated interpreter with an empty environment, CPU, memory, file-size and process limits, and a wall-clock timeout. |
| Security Lab | Active tests require explicit authorization, run only against configured targets, use non-destructive marker/canary payloads and are rate-capped. |
| Errors | Unhandled errors return a generic 500; stack traces are never sent to clients. |

## Known limitations

- The custom-evaluator sandbox is defence in depth, not a hardened jail: network access
  is not blocked at the OS level, and `RLIMIT_NPROC` is ignored for root. Run untrusted
  evaluator code in a container with `--network none`.
- The SSRF guard resolves DNS before connecting; DNS rebinding is not fully prevented.
  Shared deployments should add egress filtering.
- Rate limiting and the job queue are in-process; multi-instance deployments need a
  shared limiter (e.g. at the reverse proxy).
- Dashboard API keys are kept in the browser's `localStorage`; the strict CSP reduces,
  but cannot eliminate, XSS risk. Prefer short-lived, project-scoped keys.
- Security Lab results are indicators from a finite test set, not proof of security.
