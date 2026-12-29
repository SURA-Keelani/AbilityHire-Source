# Bounded local performance and load baseline

This is a preliminary HTTP/backend baseline, not a production capacity
test. The database integration and logical backup/restore rehearsal
were confirmed by the developer before this checkpoint. Reuse only the
two fictional job rows in **abilityhireqa**; do not change, restore or
load-test the application database or restored copy. The dedicated
runner checks the QA database, user, scoped grants, and fixture titles
and provides a unique preflight marker. It binds only to loopback and
permits a narrow GET workload and sample-matching POSTs. The DB-backed
GET routes set the MySQL session to read-only before their queries.
The standard server and deployment configuration are unchanged.

## Run on Windows

Use the clean, previously audited release virtual environment.
Stop other AbilityHire servers if practical to reduce interference.
From the repository root:

```powershell
git pull --ff-only
.\.venv-release\Scripts\python.exe performance_qa.py serve --port 5004
```

Enter the generated **QA MySQL password**, never the root password;
no password is printed or saved. Do not change .env. Expected:
`QA Performance server: http://127.0.0.1:5004`.
Offline semantic inference is enforced; no model downloads occur in the
benchmark. If the model is unavailable, prepare its cached public model
files separately using the existing explicit setup command:
` .\.venv-release\Scripts\python.exe -m website.semantic_matching `
while internet access is available, then restart the QA server.

Keep that server running. In a second terminal in the repository root:

```powershell
.\.venv-release\Scripts\python.exe performance_qa.py run --port 5004
```

The preflight must identify the dedicated QA server and both synthetic
jobs, not a normal server. The HTTP workloads are fixed; there is no
external target URL, credentials, upload, or application submission.
The client does not follow redirects or load browser assets or map tiles.
Do not change the fixture data or concurrently browse the QA server.

## Workload and metrics

- GET stages at 1, 4 and 8 concurrent requests: each has 24 mixed
  requests, six each to home, jobs, accessibility map and readiness.
  Jobs/map check for the actual synthetic listing, not merely HTTP 200.
  Readiness verifies the expected JSON. Preflight warms some queries;
  the first GET stage can still include template compilation.
- Keyword matching: 4 requests sequentially, then 8 with 4 concurrent
  clients. Semantic matching: first HTTP request separately (after startup warm-up attempt), then 4 sequential and 6 with 2 concurrent clients.
  Both use the same six fictional sample listings, Python/SQL, an
  anonymous CSRF session, and actual matching handlers. Verify the
  expected results and reported engine, not merely an HTTP 200.
  Keyword fallback is counted separately, never as semantic success.
- At most 23 matching POSTs per complete run, below the existing
  50-request process-local rate limit if the server is fresh. Restart
  the dedicated server before reruns. Stop further load after a failed
  stage. Requests have finite socket timeouts and bounded response size.
- p50/p95 use nearest-rank on successful client-request times;
  max is the slowest successful request. Successful requests per second
  uses measured stage wall time (includes anonymous session GET setup
  for matching; POST latency itself excludes setup). A batch timer
  includes client thread scheduling. The numbers are not browser
  rendering times or pure SQL timings.
- Provisional review budgets: GET aggregate p95 <= 1000 ms;
  keyword POST p95 <= 1500 ms; warmed semantic POST p95 <= 8000 ms.
  These are starting review thresholds, not promises or SLAs. The first
  HTTP semantic request after attempted warm-up uses the same 8000 ms threshold.
  Any invalid response/timeout is FAIL; a slow stage or semantic fallback
  is REVIEW. Very small sample counts make tail percentiles unstable.
  Expected result if model is ready and all stages stay within the
  provisional budgets: 8 PASS, 0 REVIEW, 0 FAIL (measured stages).
  A REVIEW is valuable measurement, not grounds for hiding the result.

The code does not use third-party load-test dependencies. Automated
unit regressions exercise metrics, fixed workloads, marker rejection,
CSRF setup and semantic fallback classification; they do not execute
a real server or model. The real baseline is obtained with the local
two-terminal rehearsal. Record machine CPU, RAM, Python version, MySQL
version and concurrent workloads alongside the numbers; optionally use
Windows Task Manager to observe CPU and RAM peaks. This is read-only
synthetic HTTP traffic on two DB rows and six sample jobs, not 8
distinct authenticated users. Further benchmarks need representative
synthetic volume, concurrent writes, long-running workload, PDF
isolation, target hosting and actual user/browser measurements. The
single-process model lock serializes inference; do not remove it just
to improve throughput. Stop the QA server with Ctrl+C when finished.

MySQL read-only session documentation:
https://dev.mysql.com/doc/refman/8.4/en/set-transaction.html


## Optimization checkpoint — 2026-12-29

Developer-confirmed baseline (same local QA server, six sample jobs):
4 concurrent GET p95 42 ms / 186.4 successful requests/s; 8 concurrent
GET p95 72 ms / 188.4 successful requests/s. Keyword p95 191 ms
(sequential) and 42 ms (four concurrent); semantic first request
31,248 ms; warmed p95 340 ms (sequential) and 717 ms (two concurrent).
Eight measured stages passed with zero fail/fallback. These are one small
run; the variable keyword throughput includes session setup, and the
small sample sizes limit the significance of differences.

The updated release and isolated QA servers now load and validate the
cached local semantic model with two fictional bilingual strings before
binding the listener. The startup duration is printed separately. A
failed warm-up keeps the existing keyword fallback and is not treated
as successful semantic inference. Configuration-only --check and the
development server do not preload. This moves startup cost rather than
eliminating it; model readiness now precedes serving when warm-up
succeeds. No model or dependency version is changed.

Public matching requests opt into an in-process job-chunk embedding
cache. It is content-hash keyed, scoped to the current model, limited
to 2,048 vectors of at most 4,096 bytes each (roughly 8 MiB payload plus
overhead), and expires entries on subsequent cache access after five
minutes. Editing a description changes its hash; closed or hidden
listings are excluded by fresh DB queries before scoring. Removed/edited
vectors may remain in process memory until expiry cleanup, LRU eviction
or restart, but are not used for missing current listings. User-entered
skills, CVs, identities and search results are never cached or persisted.
Injected encoders bypass the shared cache. No ranking weights,
eligibility rules or inference lock were removed.

Restart the QA server on port 5005, using the same clean release
environment. The marker version changes to reject an old server.
Compare startup warm-up duration, first HTTP semantic request, warmed
semantic p95 and throughput against the baseline. No assumption of
speedup until measured. Unit tests use deterministic vectors and cannot
prove real model equivalence at every floating-point rounding boundary.

The separate read-only plan inspection is optional:
```powershell
.\.venv-release\Scripts\python.exe query_plan_qa.py
```

It executes plain EXPLAIN, not EXPLAIN ANALYZE, using the QA account
against three representative public listing queries. It does not
change schema, indexes or records. With only two synthetic listings a
table scan may be the best plan; do not add indexes or cache live query
results without representative-volume measurements. No schema migration
or production cache has been added.
