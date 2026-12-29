# AbilityHire — static security review (2026-12-28)

## Scope and evidence

Reviewed the developer's Bandit JSON report from the release-profile commit
`247f79d` (2,529 lines scanned; zero skipped files; no suppression directives
reported). Reported severities: 0 high, 26 medium, 6 low. A static warning is
not proof of an exploitable vulnerability. The review traces the reported
interpolations and values in application source; it is not a comprehensive
penetration test or a claim that the application is vulnerability-free.

The earlier dependency scan yielded 13 rows across chromadb/orjson, 8 distinct
advisories; the clean release environment excludes both and the developer
reported no known vulnerabilities from pip-audit. The local development
environment still has the held packages; keep it private and loopback-only.

## Findings and disposition

Line numbers below refer to the original Bandit report, before this change.

| Rule | Occurrences | Disposition |
| --- | ---: | --- |
| B608 | 26 | Reviewed: interpolations use fixed SQL identifiers/fragments, and external values are bound separately. No injection path identified at the reported locations. Retain the checks; validate against real MySQL in the integration phase. |
| B105 | 5 | Reviewed: two empty invalid-password sentinels, two integer endpoint rate limits, one empty unauthenticated report-token sentinel. Not embedded secrets. Explicitly reject invalid password lengths in authentication and use None for the absent report token. Leave integer limits unchanged. |
| B110 | 1 | Corrected: a failed readiness cursor close was swallowed. Log a fixed generic warning and return not-ready (503), without logging the underlying exception or connection information. |

### B608 source tracing (26)

- `admin.py:136,150` (2): shared public_visibility/hidden_flag and
  SELECT_CODES are fixed fragments; state branches select fixed conditions,
  validated job ID is a parameter. No input becomes an identifier.
- `auth.py:59,181,266` (3): identifiers come from the two-entry ACCOUNTS
  mapping; registration role is checked, the lookup iterates only that
  mapping, reset role comes from a lookup in the same mapping. Emails, hashes,
  profile fields and IDs are bound variables.
- `health.py:19` (1): identifiers come from the fixed TABLES tuple,
  not request data.
- `moderation.py:18` (1): the only allowed aliases are job and j; unknown
  aliases are explicitly rejected before interpolation.
- `views.py:36,82,158,261,313,377,498,742,751,987,1047,1081` (12):
  fixed visibility/accommodation fragments; filter_sql selects a fixed
  predicate per validated accommodation code, and appends values as
  parameters. Search text, city, listing IDs, user IDs and owner IDs are
  bound. The edit route maintains publisher ownership in its WHERE clause.
- `views.py:643,677,746,756` (4): FIELDS and APPLICATIONS are static
  SQL fragments; filter_applicants appends only fixed predicates,
  and the caller passes validated filter values with owner ID as parameters.
- `views.py:873,906,911` (3): role-based table/column names and update
  fields are chosen from two fixed alternatives. The request's profile
  fields and logged-in user ID remain bound parameters.

Do not replace these reviewed fragments with request-supplied SQL. SQL
parameters are for values, not identifiers; fixed identifier choices or explicit
allow-lists are required. See OWASP SQL Injection Prevention:
https://cheatsheetseries.owasp.org/cheatsheets/SQL_Injection_Prevention_Cheat_Sheet.html

### Regression and rerun

Added tests for bound account lookup, public job search, accommodation and
applicant filters, moderation alias restriction, invalid login lengths, and
cursor-close readiness failures. Run locally in the original development
environment:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m bandit -r website main.py serve.py deployment_config.py -f json -o bandit-report-after.json
```

No rule exclusions, severity changes, or nosec directives were introduced.
B608 and integer rate-limit B105 warnings can still appear; zero raw scanner
warnings is not the criterion for this review. Inspect any new or changed
findings. Keep the raw local report out of Git (ignored by .gitignore).

## Remaining release gates

- Run the full local regression suite and rerun Bandit. The new route tests
  require Flask and local dependencies; the change was syntax-checked and
  dependency-free baseline checks ran in the editing environment.
- Verify the private release profile with the clean virtual environment,
  real MySQL, model inference, and health endpoints, without ChromaDB.
- Database audit: verify runtime account permissions, schema and indexes,
  isolated test transactions, recovery backups and retention.
- Private web security testing: CSRF coverage, authorization/ownership,
  XSS/template escaping, upload limits, proxy and HTTPS, logging, rate limits
  and admin MFA. Rotate any exposed secrets (including the earlier shared
  development Flask secret) without copying them into chat or source.
- Do not open the application publicly until these gates are satisfied;
  do not assume the static findings disposition proves all routes are secure.

### Static rerun and database metadata audit

The developer's Bandit rerun after the fixes reported 26 medium and 2 low
findings, no high severity or high confidence findings, and zero skipped code.
The remaining counts match the reviewed SQL-fragment and endpoint rate-limit
diagnostics. A full test run still needs separate confirmation.

Run the read-only metadata probe using the existing runtime account:

```powershell
.\.venv\Scripts\python.exe database_audit.py
```

The script uses a read-only MySQL transaction and queries the session account,
direct GRANT metadata, database metadata, indexes, foreign key references and
transport status. It rolls back and closes the cursor without changing
records/schema/permissions; it does not read user rows. It prints only
coarse statuses and expected schema-object labels, not raw grants, account names
or connection details. PASS means the checked condition matched; REVIEW means
an impartial additional check is required (e.g. roles are not fully resolved,
a loopback connection has no TLS, or an optional operational index is missing);
FAIL blocks release. Exit code 0 = all checks passed, 2 = at least one review
without failures, 1 = any failure or an incomplete audit.

The privilege check permits only directly granted DML on the selected schema
or expected tables, plus global USAGE. It rejects DDL, global DML, other-schema
grants and delegation options; roles and non-simple grant formats require DBA
review. It does not establish that the minimum necessary write permissions are
present for every workflow. Index/foreign-key metadata checks are not a test
of historical row integrity or exact DDL equivalence. Transport status only
checks a session cipher, not server identity verification. Backup restoration,
transactions and remote TLS configuration remain separate release gates.

Run full tests again and keep any local metadata output private if needed.
Do not grant additional privileges or apply schema migrations simply to make
this read-only report green. Review findings first.

### Database rerun and anonymous HTTP rehearsal

The developer removed the unnecessary table-scoped CREATE privilege on
password_resets from the actual runtime account. The subsequent local metadata
audit reported 11 PASS, 1 REVIEW (loopback transport without TLS), 0 FAIL.
No database rows or tables were removed. Production remote DB TLS, restore
testing and authenticated transaction tests remain open.

Use the clean, audited release environment for a loopback HTTP security
rehearsal (not public hosting). From the repo root in PowerShell:

```powershell
$env:ABILITYHIRE_PROFILE = "release"
.\.venv-release\Scripts\python.exe serve.py --check
.\.venv-release\Scripts\python.exe serve.py --port 5001
```

Keep this server terminal open; open a second terminal in the same repository:

```powershell
.\.venv-release\Scripts\python.exe web_security_audit.py --port 5001
```

The script only connects to 127.0.0.1, does not follow redirects, does not
submit real identities or application IDs, and discards response cookies.
It checks health endpoints, the release-only selector, security headers,
anonymous protected routes, basic cookie flags, cross-site/missing-origin
POST rejection, the logout method restriction and anonymous application
submission. Expected for this rehearsal: 18 PASS, 3 REVIEW, 0 FAIL.
REVIEW explicitly indicates HTTPS/Secure/HSTS on the actual proxy, inline CSP,
and authenticated role/token/upload tests that still need to be done. It is
not an authenticated penetration test or a claim of WCAG/security conformance.
For the full test suite, use the original development environment with default
development profile; its optional vector tests are not evidence of vector
availability in the release environment.

### Anonymous HTTP rerun and form-token checkpoint

The developer confirmed 18 PASS, 3 REVIEW, 0 FAIL on the initial live
loopback release rehearsal. The subsequent change adds an unpredictable
session-bound form token to the 28 POST forms in 20 maintained templates,
including signup, login, logout, job search, CV import, job application,
favorites, notification, settings, employer and admin forms. All unsafe
requests now require a single valid form_csrf field, in addition to the
existing same-origin/Fetch Metadata check and endpoint rate limits.
Existing per-feature admin, reporting and tracking tokens remain in place.
GET filter forms do not include form tokens, and session rotation clears the
old token. CV request size is capped before parsing the multipart body.

Old pages opened before the update must be refreshed before submitting.
A failed token returns 403; oversized CV bodies return 413. There is no
credential/token logging and no schema migration. Legacy isolated mocked
route tests keep their existing explicit TESTING bypass, while dedicated
security tests use SECURITY_TESTING to exercise the real middleware.

Restart the release server after updating. The revised local web audit
uses a temporary anonymous login-page token and its anonymous session
cookie in memory to confirm that an invalid token is refused and a valid
token still cannot make an anonymous application. No real account or job
ID is sent. Expected local result: 21 PASS, 3 REVIEW, 0 FAIL. Review items
remain for transport security, strict CSP, authenticated role boundaries
and upload testing. The audit is not complete until the full suite and
real role/permission tests pass. See OWASP CSRF prevention guidance:
https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html

### Nonce-based CSP checkpoint

The developer confirmed the form-token live rerun on local port 5002:
21 PASS, 3 REVIEW, 0 FAIL. The subsequent CSP change authorizes the shared
external JavaScript with a fresh random per-response nonce and
strict-dynamic (self fallback for older browsers); explicitly blocks inline
script handlers and inline style attributes; and disallows base tags.
Stylesheets remain same-origin. The maintained 30 route templates were
reviewed: remove the inline delete confirmation handler and replace with a
delegated external-script confirmation, move the vector summary margin to
the shared CSS, and rebuild the two password recovery templates with the
existing bilingual auth design and form CSRF token. Preserve the OSM frame
allowlist, local settings, and password-reset no-referrer policy. Unused
historical templates are not covered by this maintained-route review.

The updated web audit checks that the nonce in the login page script
matches the CSP header and that inline code is not permitted.
Expected result: 22 PASS, 2 REVIEW, 0 FAIL. Unit tests cover unique nonces
across requests and maintained template policy. Inspect the browser console
and verify display preferences, Arabic/English switching, password recovery,
CV upload (fictional PDF only), map iframe, and delete confirmation (cancel
or use a synthetic listing) under the new policy. A restrictive CSP is
defense-in-depth, not automatic proof of no XSS. HTTPS and authenticated
role/permission, upload and transaction tests remain open.

### Authorization and CV upload regression checkpoint

The developer confirmed the loopback CSP audit: 22 PASS, 2 REVIEW, 0 FAIL,
and a successful full regression test run before this checkpoint. This
change adds a dedicated suite with SECURITY_TESTING enabled, actual
Flask request handlers, signed test-client sessions, real password hash
verification at the login handler, and a mocked MySQL connection. It
checks cross-role access, session expiry, admin boundaries, cross-owner
job edit/delete/application-status writes, and both admin form tokens.
The delete handler now validates the ID, uses the current publisher's
identity, rolls back a zero-row deletion, reports no success for an
unowned/missing job, and closes the cursor.

CV tests submit fictional PDFs through real multipart requests, check
CSRF, spoofed signatures, incorrect extensions, duplicate uploads, size,
encrypted PDFs, page limits, actual skill extraction, response no-store,
and absence of fixture identifiers/skills in session state. Multiple
files or unexpected file fields now receive a user-visible rejection.
The existing optional guest CV suggestion flow is preserved: it does
not create an application or store a document. This deliberately tests
the current local prototype behavior rather than making a new
authentication requirement. pypdf must be installed for these tests.

Run from the project directory in PowerShell:
```powershell
$env:ABILITYHIRE_PROFILE = "development"
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_authorization_upload_security.py -v
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

These tests do not contact MySQL or a running server, and do not certify
database-level ownership enforcement, real account behavior, browser
upload behavior, or resistance to resource exhaustion. The in-process
PDF parser's byte/page/text checks are not a hard memory or time
sandbox. Before public deployment, use separately isolated resource-
limited processing (or disable uploads), assess abuse controls, and
verify authorization with synthetic accounts against a disposable DB.
Keep the anonymous HTTP audit's authenticated/transport reviews until
the corresponding live checks have been performed. OWASP references:
https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html
https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html

### PDF process-isolation checkpoint

Replaced the in-process CV parsing entry point with a one-shot
resource-limited child (Windows Job Object / Linux rlimits), bounded
stdin/stdout protocol, wall-clock timeout and single concurrent worker.
Existing PDF and CSRF validation remains. The parser does not import
the web app or receive its database credentials. See
docs/PDF_ISOLATION.md for platform limits, verification and the remaining
OS permission/network sandbox requirement. The production profile
intentionally holds PDF import until that requirement is met; manual
skill matching remains available. Local Linux pure-module tests
exercise real parser processes, timeout, crash and reply limits; the
Windows and Flask integration checks must be run in the developer's
environment before declaring the stage verified.
