# Local development and private release setup

## Prerequisites and scope

Python 3.11/3.12, MySQL 8.x (the QA rehearsal used 8.4), Git and PowerShell
on Windows. Linux CI uses Python 3.12 on Ubuntu 24.04. Node.js/Chrome are
needed for selected browser audits, and Caddy for the local HTTPS rehearsal.
The release AI dependencies and model cache can be large.
Use a private checkout of the maintained `refactor/abilityhire-foundation`
branch. The historic main branch is not the maintained candidate.
Do not make the repository public or share Git credentials.

## Existing Windows checkout

Do not re-create an existing virtual environment, overwrite .env or import a
schema into a populated MySQL database. Check your branch and state first:

```powershell
git branch --show-current
git status --short
```

If on the intended maintained branch with a clean checkout, sync via
`git pull --ff-only`. Use the existing audited .venv-release for release
rehearsals. Verify without mutating the database:

```powershell
.\.venv-release\Scripts\python.exe -m pip check
.\.venv-release\Scripts\python.exe release_readiness.py --version 0.1.0-rc.1
```

The provisional candidate check must report 3 PASS, 8 PENDING, 0 FAIL.
It is offline, does not read .env or connect to MySQL and is not approval
for production hosting.

## New, disposable development setup only

Use a dedicated MySQL instance/database containing no existing user data.
The clean `Database/schema.sql` explicitly names the database `abilityhire`:
inspect and verify that this name belongs only to the empty disposable
instance before an administrator imports it. If it already exists or has
tables, stop; never replace, drop or migrate it automatically. The clean
schema incorporates all four migrations. For tested isolated fixture
provisioning, follow [Database recovery](DATABASE_RECOVERY.md) instead:
it uses separate dedicated QA and restore schemas and a QA account.

For a fresh checkout with no .venv, use a Python 3.12 interpreter:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path -LiteralPath .env)) { Copy-Item .env.example .env }
```

Edit only your private .env with a unique Flask secret, database host/name
and dedicated non-root account credentials for the disposable instance.
Generate a high-entropy secret locally using Python's secrets module,
keep it private and never paste it in a screenshot or commit.
Use the least necessary database permissions; the runtime is not a
migration administrator. Set ABILITYHIRE_ENV to local and
ABILITYHIRE_PROFILE to development for the basic local GUI. Leave public
origin and SMTP credentials empty, and do not expose any listener.
The application cannot be safely run against the historical dumps.

```powershell
.\.venv\Scripts\python.exe main.py
```

Browse `http://127.0.0.1:5000`. Stop it using Ctrl+C. All demonstration
accounts, roles and job listings must be invented.

## Clean release environment

If .venv-release does not yet exist, create it separately; do not mix with
development-only held vector packages:

```powershell
py -3.12 -m venv .venv-release
.\.venv-release\Scripts\python.exe -m pip install -r requirements-release.txt
.\.venv-release\Scripts\python.exe -m pip install -r requirements-audit.txt
.\.venv-release\Scripts\python.exe -m pip check
.\.venv-release\Scripts\python.exe -m pip_audit --strict
```

Resolve findings before proceeding; do not bypass a failed scan or blindly
upgrade/downgrade. The Linux CPU-wheel CI uses a complete installed package
inventory and maps PyTorch's CPU local version suffix to its public advisory
version. See [CI quality gates](CI_QUALITY_GATES.md). The above Windows
commands assume packages available from the normal package source; if that
audit rejects a package version, investigate it rather than ignoring it.

Optionally prepare the public pretrained semantic model explicitly, with
internet available, then test local inference:

```powershell
.\.venv-release\Scripts\python.exe -m website.semantic_matching
```

Do not upload private CVs or queries to an external inference API. Use
the release WSGI server only with the intended synthetic DB and private
environment configuration:

```powershell
$env:ABILITYHIRE_ENV = "local"
$env:ABILITYHIRE_PROFILE = "release"
.\.venv-release\Scripts\python.exe serve.py --check
.\.venv-release\Scripts\python.exe serve.py --port 5001
```

Only start after configuration/readiness succeeds. The loopback endpoints
`/health/live` and `/health/ready` verify different conditions. Stop with
Ctrl+C. Do not use production mode on a direct HTTP listener.

## Reproduce verification

| Scope | Procedure |
| --- | --- |
| Unit / integration-like isolated routes | `python -m unittest discover -s tests -v` with active release environment |
| Full CI test policy | `python ci_quality_gate.py tests` (CI uses dummy DB/environment settings and an explicit optional test hold; avoid running with actual production credentials) |
| JavaScript tests | `node --test tests/test_accessibility_audit.cjs tests/test_authenticated_accessibility_audit.cjs` |
| Real MySQL synthetic fixtures / restore | [Database recovery](DATABASE_RECOVERY.md) |
| Measured local performance | [Performance QA](PERFORMANCE_QA.md) |
| Browser accessibility | [Accessibility QA](ACCESSIBILITY_QA.md) |
| Local structured log monitoring | [Observability](OBSERVABILITY.md) |
| Disposable HTTPS with Caddy | [Staging QA](STAGING_QA.md) |
| Candidate preflight, manifest and next gates | [Production release](PRODUCTION_RELEASE.md) |

Never rerun a destructive setup or fixture-seeding step against a populated
schema. Don't use real data, deploy publicly, or expose loopback ports.
This is a portfolio-ready documentation workflow, not a live service setup.
