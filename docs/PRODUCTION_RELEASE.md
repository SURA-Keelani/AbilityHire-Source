# Production readiness and release management — private candidate

Status: preparation only, not deployment or launch approval. The suggested
first version is 0.1.0-rc.1 (provisional; owner may choose another RC).
Keep the repository private; main is the historic branch, not the
candidate baseline. No host, domain, production database, public
certificate, secret store or paid service is provisioned by this change.

## Local release candidate preflight

After reviewing the feature PR and its aggregate quality gates, merge
into refactor/abilityhire-foundation, sync the branch, and stop previous
QA processes. From the clean project checkout in PowerShell:

```powershell
git status --short
.\.venv-release\Scripts\python.exe release_readiness.py --version 0.1.0-rc.1
```

Expected: 3 PASS, 8 PENDING, 0 FAIL. This is a non-network, read-only
preflight of committed inputs, direct installed release requirements,
pip check, synthetic production config and held dependency exclusions.
A dirty/untracked checkout fails without printing paths. It does not
read .env, inspect real credentials, run migrations, start a listener,
or grant production approval. Use the existing clean release
environment; if a requirement is missing, review install/audit steps in
docs/DEPLOYMENT.md. No dependency upgrade is performed automatically.

For a private candidate manifest tied to the exact commit:

```powershell
$folder = Join-Path $env:LOCALAPPDATA "AbilityHire-Releases"
New-Item -ItemType Directory -Force -Path $folder | Out-Null
$manifest = Join-Path $folder "0.1.0-rc.1-manifest.json"
if (Test-Path -LiteralPath $manifest) { throw "Manifest already exists; choose a new filename." }
.\.venv-release\Scripts\python.exe release_readiness.py --version 0.1.0-rc.1 --json | Set-Content -Encoding utf8 $manifest
if ($LASTEXITCODE -ne 0) { throw "Candidate preflight failed; do not use the manifest." }
Get-FileHash -Algorithm SHA256 -LiteralPath $manifest
```

Keep it outside the repo. It includes commit SHA, Python version,
direct package versions, SHA256 of committed release requirements,
schema/migrations, proxy/workflow and this runbook, and pending gates.
It is not signed, a full dependency lock, a production credential
validation or deployment attestation. Do not overwrite a prior approved
manifest; choose a new RC identifier if the candidate changes.

## Owner release evidence and stop/go checklist

Record UTC date, exact candidate SHA, target environment, operator,
test result, evidence reference and unresolved items in a private release
record. Never attach secrets, real CVs, sessions, dumps or private
certificate keys. Existing local evidence is useful, but rerun relevant
tests against the new candidate and actual target before accepting it.

- CI: release build/tests, static scan and aggregate gate on the exact
  proposed/merged commit. Review LOW/MEDIUM findings and resolve or
  document mitigations before pilot. No ignore-vulnerability exceptions.
- Database: compare prior schema/version and migrate a restored copy
  using the exact migration order; run FK, unique and role/write tests.
  Existing clean-schema QA restore is not proof of upgrade compatibility.
- Performance: repeat measured load with representative synthetic data
  and target resources; agree p95/error budgets and warm-up threshold.
- Accessibility: repeat public and authenticated checks, real screen
  readers and keyboard journeys; resolve review items and test map
  alternatives. Automated results are not WCAG certification.
- HTTPS: repeat deployment checks using actual target proxy, trusted
  certificates, canonical host, secure cookies and blocked direct backend.
- Monitoring: verify readiness/liveness, alert routing/redaction, rotation,
  storage capacity, incident owner and restore escalation.
- Release holds: ChromaDB/orjson excluded; production PDF processing
  disabled pending real OS isolation. No real CVs, SMTP or external
  maps until their own enablement reviews. Review auth/admin MFA
  and edge throttling, privacy/retention/reporting, matching fairness.
- Explicit owner acceptance of target and evidence before private pilot;
  separate public-launch decision. Missing or failed gate = stop.

## Target environment and secret handling (not yet selected)

Initial topology is one unprivileged Linux service account running
Waitress on loopback, Caddy at the HTTPS edge, MySQL on a private
interface. Choose OS, host capacity, domain and budget first. Provision a
separate staging environment, dedicated non-root runtime and migration
accounts, minimum grants, and an encrypted secret store. Configure
production mode, release profile, canonical HTTPS origin, strong unique
session key and runtime DB credentials outside the repo; do not copy
development .env or QA credentials. Rotate any historically exposed
secrets. Preserve stable session keys across normal rollout; plan
rotation and user-session invalidation separately. Restrict readiness
and DB access, secure backups, and external alert destination.

Resolve an exact transitive dependency lock for the chosen OS and Python
version, with hashes and reviewed package sources; rebuild in an empty
environment, run pip check, dependency audit and the test suite. The
current Linux CI uses CPU PyTorch; the Windows candidate manifest is
not a lock for Linux. Prepare and test model assets offline under the
service account. Never download models on live requests.

## Deployment and migration procedure (operator-run, after approval)

1. Record previous deployed commit/config, verified dependency lock,
   current schema version, app health, and approved target. Back up
   production DB to encrypted off-host storage before changes; verify
   checksum and restore into an isolated database; measure RPO/RTO.
2. Schedule maintenance if incompatible changes or writes are possible.
   Drain/stop writes and verify that no old app version is still writing.
   Confirm DB target and separate migration account; apply only the
   ordered unapplied migrations reviewed on a restored prior-version
   staging copy. MySQL DDL can commit implicitly; do not assume an
   encompassing transaction rolls back DDL. No automatic schema import,
   destructive reset, or blind re-run of all historical migration files.
3. Stage the candidate from the reviewed exact SHA/tag alongside the
   previous release, build from the target lock, run configuration and
   DB-readiness check with injected secrets, validate target Caddy config,
   perform service warm-up and confirm local-only upstream. Do not reuse
   the disposable abilityhire.test staging Caddyfile as public config.
4. Switch traffic only after ready. Execute liveness/readiness, TLS and
   canonical redirect checks, authorization/CSRF, synthetic test account
   journeys, matching labels/holds, redacted logging, alert and latency
   checks. Use controlled accounts and clean up synthetic artifacts.
5. Observe agreed error/latency budgets and real external alerts for
   the approved observation window. Record deployment SHA and evidence.
   No blind automatic deployment from a push; use an explicit owner
   gate and a restricted environment after provider selection.

## Rollback and recovery

Stop rollout on readiness failure, unexpected 5xx/latency, privilege
regression, migration error, privacy/secret exposure or data inconsistency.
Withdraw traffic and stop writes as needed, preserve redacted diagnostics,
and notify the release owner. Revert to the previously verified app
artifact/config only if it is compatible with the current schema. If
schema/data changed incompatibly, use the reviewed recovery plan; restore
to a separate database, validate counts/content and authorization, then
switch after approval. Reconcile writes since backup; restoring over the
live DB can lose data. Do not automatically reverse migrations or drop
tables. Re-run smoke tests, verify monitoring and record cause, RPO/RTO,
affected writes and follow-up actions before resuming.

## Version and release workflow

Use a dedicated feature branch and PR; repository settings do not enforce
branch protection on the current private plan, so manual review is
mandatory. After merge and evidence review, check the exact baseline
commit's CI. Choose an unused RC version, and create an annotated tag only
on the approved commit (never on historic main or a dirty checkout).
An RC tag identifies source, not a public release or production approval.
Do not move or reuse an existing published tag; increment the RC number.
After approval, use `git tag -a <approved-rc-tag> <approved-commit>` and
`git push origin <approved-rc-tag>` (placeholders, not ready-to-run).
Do not create a public GitHub Release, upload databases, or change
repository visibility. Provider-specific automation and public deployment
are deferred until target, credentials and owner approval are in place.
