# Deployment readiness — private rehearsal

The deployment entry point uses Waitress, a single-process threaded WSGI server. This is not a public launch. Local development via `main.py` is unchanged. Keep the GitHub repository private: legacy history may contain sensitive data and credentials. Use fictional users and jobs only.

## Windows rehearsal (existing virtual environment and MySQL)

Stop the development server first. From the repository root:

```powershell
git pull --ff-only
.\.venv\Scripts\python.exe -m pip install -r requirements-deploy.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe serve.py --check
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe serve.py
```

Keep `ABILITYHIRE_ENV=local` (the default) for this HTTP rehearsal. The runner requires an explicit strong SECRET_KEY and non-root MySQL credentials from the private environment or .env. It binds only 127.0.0.1:5000. It will not start if the runtime account cannot read required schema/migration tables. Existing installations must already have migrations 001–004 applied; the runner never modifies the database. Use `--port 5001` if 5000 is occupied.

In another PowerShell window:

```powershell
Invoke-RestMethod http://127.0.0.1:5000/health/live
Invoke-RestMethod http://127.0.0.1:5000/health/ready
```

Expected statuses: ok and ready. Readiness returns 503 without raw DB errors when a required table cannot be queried. It does not prove write privileges, column compatibility, model availability or full application correctness. Check all three roles, posting and moderation, saved jobs, job applications, notification status changes, matching (keyword/semantic/vector), accessibility map and language switching in the browser. Use synthetic CV PDFs only: the underlying HTTP server can spool request data to temporary files even though Flask's CV upload stream uses memory.

## Dependency gate

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-audit.txt
.\.venv\Scripts\python.exe -m pip_audit
```

Keep the full output for review; no automatic dependency fixes. Audit all installed optional AI, vector and PDF dependencies too. An audit requires network access to package/advisory services; a clean scan is not proof of security. After resolving findings, lock the tested Python version and exact transitive versions on the target OS, rebuild a clean environment and repeat the tests.

## Target architecture (not provisioned yet)

One private Linux host initially, with an HTTPS reverse proxy listening publicly and Waitress listening on loopback; MySQL 8.4 or compatible MySQL 8 on a private interface with a least-privilege runtime user. Use a separate migration account; snapshot and test restores before upgrades. Persistent storage is required for MySQL, the local Hugging Face model cache and Chroma index (`~/.abilityhire/vectors-v1`). Run as an unprivileged service account, not root. Do not share a Chroma directory among independent worker processes. Measure memory, disk, CPU and latency before selecting instance capacity; the model download is hundreds of MB. Prepare the semantic model in the clean release environment before a pilot. **ChromaDB remains local development only** while its security advisories are unresolved:

```bash
python -m pip install -r requirements-release.txt
python -m website.semantic_matching
```

Run as the same service user and verify offline inference in the release environment. Demo vector checks remain available in the development environment only.

For an isolated HTTPS staging environment only, set `ABILITYHIRE_ENV=production`, an actual canonical HTTPS `PUBLIC_BASE_URL`, a fresh strong SECRET_KEY and the DB credentials via the host's secret store. The factory forces secure session cookies and restricts allowed hosts; it rejects noncanonical or non-HTTPS requests. Never start the Flask development server in this mode. Configure the single local reverse proxy to overwrite X-Forwarded-For and X-Forwarded-Proto with trusted values, preserve the canonical Host, reject unknown hosts, enforce body-size/time limits, and restrict readiness probes to monitoring. Waitress trusts only 127.0.0.1 and these two headers in production mode. Do not expose its port to the network. The proxy must terminate valid HTTPS and handle HTTP redirects itself. Do not enable HSTS for a temporary or misconfigured domain. Verify spoofed header rejection, secure cookies, redirects, cross-origin POST rejection and authenticated sessions in the target environment. Do not use a general PaaS forwarding chain with these settings without adapting and testing the trust boundary.

## Gates before public release

- Review historical commits and rotate exposed secrets; do not simply make the private repository public. Do not copy local real accounts or historical dumps.
- Resolve dependency audit findings and repeat independent application security testing; add ordinary-form CSRF tokens, strict CSP, edge rate limits, admin MFA, and abuse monitoring. Review session and reset flows and email configuration; do not enable SMTP until verified.
- Test real MySQL transactions, migrations from the prior version, backups/restores, disk failure, concurrency, model cold-start and vector consistency. The local limiter and vector index are single-process only.
- Conduct accessibility testing with keyboard, zoom, screen reader and Arabic/English layouts. Publish privacy/retention and reporting policies; no disability disclosure should be required; review matching fairness and employer-reported claims. User-facing ranking is advisory, not automated hiring decisions.
- Select host, budget and domain with the owner. Establish monitoring, redacted logs (never log passwords, reset tokens, CVs or session cookies), rollback procedure and explicit approval for a private pilot before any public launch.

No hosting account, DNS record, public URL, TLS certificate, production database or real-user data was created by this change.


## Dependency audit hold — 2026-12-28

The Windows development audit reported 13 rows (8 distinct advisory IDs) across chromadb 1.5.9 and orjson 3.13.0. Both were the latest versions available in the user's package index and no fix versions appeared in the audit. Advisory references: PYSEC-2026-311, 3813, 3814, 3815 and PYSEC-2026-4403 through 4406. These findings do not establish exploitability in our embedded use, but we will not ship these packages while the hold is in place. No advisories are ignored and no version downgrade is assumed safe.

Preserve the existing development virtual environment and local vector data. Create a separate environment from the same Python version (no system site packages), with only the release requirements:

```powershell
.\.venv\Scripts\python.exe -m venv .venv-release
.\.venv-release\Scripts\python.exe -m pip install -r requirements-release.txt
.\.venv-release\Scripts\python.exe -m pip install -r requirements-audit.txt
.\.venv-release\Scripts\python.exe -m pip check
.\.venv-release\Scripts\python.exe -m pip_audit
```

The semantic stack may need a sizable download. If audit reports a new finding, stop and review; do not hide findings or automatically fix/downgrade packages. A clean audit is a prerequisite, not a guarantee of safe software. After reviewing the scan:

```powershell
$env:ABILITYHIRE_PROFILE = "release"
.\.venv-release\Scripts\python.exe serve.py --check
.\.venv-release\Scripts\python.exe serve.py --port 5001
```

The release profile disables ChromaDB on the server as well as in the matching selector. A manually submitted vector method falls back to semantic matching (or labeled keyword matching if unavailable). Production always forces this profile, and startup in a release profile refuses any installed chromadb or orjson distribution. It does not uninstall anything or remove vector data. Keep development mode loopback-only and use fictional data. Do not run the full legacy vector integration suite in a held release environment as evidence that vector matching is available there; the development suite must still pass separately. Review future fixed releases, rerun dependency/security tests and explicitly update the blocklist before re-enabling ChromaDB publicly.

The hold is a mitigation by exclusion, not a patch of the affected packages. Other release gates still apply.
