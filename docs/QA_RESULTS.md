# Quality assurance evidence

Scope: historical local/synthetic checkpoints recorded by the developer and
console screenshots on 28–29 December 2026, plus the inspected GitHub Actions
results on the merged candidate. Counts refer to separate suites or checkpoints
and must not be added to claim a single overall pass rate. Later documentation
changes do not retroactively rerun earlier experiments.

## Automated candidate build

The merged baseline `fc0ec6ec716d69667a36b6f303f4cab70e5661a2` completed
[GitHub Actions run 52422417510](https://github.com/SURA-Keelani/ABILITYHIRE/actions/runs/52422417510)
on 29 December 2026. The CI logs were inspected for these results:

| Check | Result | Scope / qualification |
| --- | --- | --- |
| Python unittest | 234 discovered: 233 passed, 1 skipped | Only the real optional Chroma test explicitly held; no actual DB fixture or external browser audit in CI |
| Node test runner | 8 passed, 0 failed | Pure JavaScript tests of accessibility audit logic |
| CPU-only PyTorch | Passed | Tensor smoke test and no CUDA/HIP backend |
| Dependency inventory | 80 distributions; no known vulnerabilities found | Strict audit of installed versions; torch CPU suffix mapped to corresponding public version; not a security guarantee |
| Bandit | 0 HIGH, 26 MEDIUM, 4 LOW; 0 scan errors | Provisional policy; findings retained, not all resolved |
| Candidate preflight | 3 PASS, 8 PENDING, 0 FAIL | Candidate checks, not production approval |
| Release quality gate | Success | Both build and static security jobs passed |

The Actions workflow verifies dependencies, not deployment. The repository's
current private plan does not enforce branch protection; owner review before
manual merge remains the policy. See [CI quality gates](CI_QUALITY_GATES.md).

## Local and synthetic execution checkpoints

| Area | Observed result | Scope and remaining work |
| --- | --- | --- |
| Database integration | 11 passing checks | Actual isolated MySQL 8.4, synthetic users/listings, rollback, FK, duplicate, role/ownership and application/notification behavior |
| Backup and recovery | 3 passing verification checks; all 17 table definitions and row/content fingerprints match | Logical restore into a separate empty synthetic schema; not previous-version migration or off-host disaster recovery |
| PDF processing | 11 isolation/release-hold tests + 8 skill/PDF tests passed | Windows bounded worker tests; local process/resource limit is not a full OS sandbox |
| Public accessibility | 41 PASS, 16 REVIEW, 0 FAIL | Automated bilingual public pages, measured flat contrast pairs and local manual follow-up; REVIEW is not PASS |
| Authenticated accessibility | 123 PASS, 6 REVIEW, 0 FAIL | Local read-only QA session rendering; no actual form submission; owner reported manual checks completed, full assistive-technology evidence not independently verified |
| Logging, monitoring & errors | 10 live-probe checks passed; 8 unit tests passed on rerun | Local HTTP status, privacy marker, request IDs and structured events; no external alert delivery |
| HTTPS staging | 14 PASS, 0 FAIL on successful rerun | Caddy internal CA verified, canonical redirect and proxy checks, CSRF, cookies/headers, release PDF hold; first run timed out, retry succeeded; not public DNS/cert validation |
| Local release candidate | 4 unit tests passed; 3 PASS, 8 PENDING, 0 FAIL | Merged candidate preflight on Windows; no actual production creds, DB or DNS |

Reproduction guides: [database recovery](DATABASE_RECOVERY.md),
[PDF isolation](PDF_ISOLATION.md), [accessibility QA](ACCESSIBILITY_QA.md),
[observability](OBSERVABILITY.md), [staging QA](STAGING_QA.md) and
[production release](PRODUCTION_RELEASE.md). The user supplied local console
evidence; raw captures, credentials, session bundles and DB dumps must not
be published or embedded here.

## Performance optimization comparison

Two small local Windows release rehearsals used two synthetic DB job rows
and six fictional matching examples. Both measured eight stages with zero
failed checks or semantic fallbacks. Values below are client-request p95,
not browser rendering or pure database time, except the first-request
measurement which was a single observation.

| Stage | Before | After | Interpretation |
| --- | ---: | ---: | --- |
| Mixed GET, concurrency 4 | 42 ms | 47 ms | Small regression, variability not characterized |
| Mixed GET, concurrency 8 | 72 ms | 63 ms | Lower observed latency |
| Keyword, concurrency 1 | 191 ms | 132 ms | Lower observed latency |
| Keyword, concurrency 4 | 42 ms | 48 ms | Small regression |
| Semantic first HTTP request (single sample) | 31,248 ms | 689 ms | Startup warm-up moved loading cost before listener; not end-to-end cold-start improvement |
| Warm semantic, concurrency 1 | 340 ms | 53 ms | ~6.4x smaller p95 in this small run |
| Warm semantic, concurrency 2 | 717 ms | 120 ms | ~6.0x smaller p95 in this small run |

Changes: load/validate the local semantic model before the listening server
starts where possible; cache bounded public job-chunk embeddings keyed by
content and model; preserve the scoring formula, lock, eligibility, and explicit
fallback labels. The separate query-plan inspection captured all three example
plans with no schema/index changes; the two-row fixture is unsuitable for
index tuning. Small sample size, one device, cached dependencies and synthetic
data prevent generalizing the latency results into production SLOs or capacity.

See [performance QA](PERFORMANCE_QA.md) for workload counts, setup, provisional
budgets and measurement definitions.

## Honest remaining risks

- Production approval is NO. Host/domain, public certificates, deployment
  automation, target dependency lock, actual secrets, previous-version
  migration and monitored rollback are still pending.
- No independent WCAG conformance, automated hiring validation, or general
  fairness claim. Contrast REVIEWs, actual submissions and full assistive
  technology journeys must be covered before certification.
- No complete external penetration test or externally validated security
  guarantee. ChromaDB/orjson held; production PDF upload disabled; edge
  throttling, admin MFA, secrets rotation and retained findings need review.
- No public credentials, real data, raw logs or original database dumps should
  be used. Keep the legacy repository private.
