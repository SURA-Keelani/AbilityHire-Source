# Operational logging, health and error handling

The single-process Waitress release writes strictly structured JSON events to stdout. An optional outside-repository log file rotates at 5 MiB with three backups (about 20 MiB retained per process). Do not share logs publicly; restrict filesystem permissions to the service operator. The file rotation policy is local size retention, not a time-based compliance policy or a multi-process log collector.

Each Flask response gets a server-generated X-Request-ID (incoming IDs are not accepted). Request events include UTC timestamp, fixed endpoint name rather than raw URL, HTTP method/status, duration, and request ID. Handled and unhandled failure events are correlated without SQL, passwords, cookies, query/body, raw URL, IP address, email, CV contents, exception string or traceback. Existing moderation audit records in MySQL remain separate. Third-party/server/proxy logs are outside this contract; configure their redaction, retention and access separately before deployment. Never log password-reset URLs at the proxy.

Generic bilingual HTTP error pages do not use database-backed context processors, preserve status/Allow headers, provide a support reference, and do not expose exception descriptions. Existing health shapes and route-specific safe redirect/error behavior remain. Exception details are deliberately excluded; investigate via correlation, reproducible synthetic tests and restricted diagnostics. In-memory or rotating-file logs are not a substitute for durable external observability. No new public metrics or fault-injection endpoint is exposed.

## Windows release rehearsal

Use the same private configuration and release environment as previous checks; run in the project directory:

```powershell
git pull --ff-only
$env:ABILITYHIRE_ENV = "local"
$env:ABILITYHIRE_PROFILE = "release"
$log = Join-Path $env:LOCALAPPDATA "AbilityHire-Logs\events.jsonl"
.\.venv-release\Scripts\python.exe -m unittest discover -s tests -p "test_observability*.py" -v
.\.venv-release\Scripts\python.exe serve.py --port 5008 --log-file "$log"
```

Leave server running. In a second terminal:

```powershell
$log = Join-Path $env:LOCALAPPDATA "AbilityHire-Logs\events.jsonl"
.\.venv-release\Scripts\python.exe monitoring_qa.py --port 5008 --log-file "$log"
```

The local probe verifies liveness/readiness, 404, 405, CSRF-blocked POST (no valid token and no mutation), unique request IDs, safe error responses, HTTP Allow and matching JSON events. A fictional sentinel verifies that raw paths/query/form are not stored in the structured stream. The unit tests inject a failing route in a test-only application and mock a DB failure; never inject faults on the running service or expose a debug route. The summary counts retained events, including expected negative tests and earlier runs; p95 is not an SLA and expected 4xx are not incidents in isolation.

## Staging / production monitoring follow-up

- Collect JSON stdout or the single-writer rotating file in an access-controlled external log backend with bounded retention.
- Probe HTTPS /health/live and /health/ready from outside the service. Liveness does not depend on MySQL; readiness fails on DB schema/access errors. Terminated process detection requires an independent monitor.
- Configure alerts for sustained readiness failure, 5xx rate, handled/unhandled failures, elevated p95 latency and storage/rotation failures; establish thresholds with representative traffic and an owner/runbook. Review recurring 403/429 patterns without storing request bodies.
- Check safe reverse-proxy access/error logs, TLS, log delivery and alerts on the real staging host. No external alert service is configured by this change; local verification is not production uptime certification.
