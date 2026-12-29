# CV PDF processing isolation — local Windows/Linux rehearsal

CVs remain optional. Use only fictional or redacted documents while
testing. Existing manual AI Job Matching remains available.

## Process and resource boundaries

The Flask route validates the multipart body, CSRF token, extension,
single-file rule, PDF signature and 2 MiB file limit before delegating.
A fresh child Python interpreter reads bytes over stdin and returns only
allowlisted canonical skill suggestions (at most 24) or a known error
code as bounded JSON over stdout. Filename, environment secrets, DB
credentials and full extracted text are not sent to the parent protocol.
No Flask, MySQL, scikit-learn or AI model is imported in the parser.
Shared text normalization moved to a dependency-free module, preserving
the matching API. No dependency upgrades or new packages are needed.

- One concurrent child per WSGI process; a busy request returns a
  bilingual friendly message, with manual skill entry still available.
- 12-second wall-time limit, followed by bounded cleanup; up to six
  seconds of CPU user time and 256 MiB of worker memory (Linux virtual
  address-space limit; Windows committed process memory limit).
- Windows: kernel Job Object is assigned before any upload bytes are
  sent, caps process memory and active processes at one, limits CPU
  user time and kills remaining job members on handle close. Launch
  the actual base Python rather than the virtualenv redirector;
  supply only the active environment's package directories. No
  site/.pth startup hooks. If the OS refuses Job Object assignment
  (for example incompatible nested jobs), refuse the upload; no
  unbounded or in-process fallback.
- Linux: set address-space, CPU, core dump and regular-file size limits
  in the worker before reading upload data; use a separate process
  group for timeout cleanup.
- Child receives only a small OS environment allowlist; stderr is not
  recorded; stdout is capped at 8 KiB, strictly decoded and validated by
  the parent. Worker error messages do not include document contents.
- Existing parser limits (5 pages, 1 MiB per decoded page content,
  80,000 extracted characters) remain. Existing in-memory app upload
  handling is retained; a WSGI server/proxy may still spool request
  data to temporary storage.

This is **resource/process isolation**, not a complete security sandbox:
the worker still runs with the server's OS identity and filesystem/network
permissions. Linux rlimits are not a network sandbox. Windows Job Objects
are not an access-control boundary. Minimized environment does not
prevent a compromised parser from reading files accessible to its OS
account. Resource caps are per process, not a service-wide memory ceiling.

Therefore the public production profile holds only the PDF import route
(503, upload form hidden). Manual matching stays enabled. Local
development and release rehearsal keep the isolated importer. Before
public PDF enablement, provision a dedicated low-privilege worker
identity/container, network-denied execution, read-only filesystem /
minimal allowed files, bounded IPC and concurrency, and independent
resource/abuse/security tests. Do not bypass the production hold by
switching the public site to the local profile.

## Windows verification

From the repository root, run these in the clean release environment
(no running server necessary):

```powershell
$env:ABILITYHIRE_ENV = "local"
$env:ABILITYHIRE_PROFILE = "release"
.\.venv-release\Scripts\python.exe -m unittest discover -s tests -p test_pdf_isolation.py -v
.\.venv-release\Scripts\python.exe -m unittest discover -s tests -p test_cv_skills.py -v
.\.venv-release\Scripts\python.exe -m unittest discover -s tests -p test_pdf_release_hold.py -v
```

Expected: 10 isolation tests, 8 PDF/catalog tests, 1 production gate
test. The tests send only synthetic files. They exercise real processes
(including timeout and crash cleanup, valid/bad/valid PDF sequence,
protocol overflow), busy rejection, env allowlist and fail-closed
production behavior. The PDF tests require pypdf installed in the selected
environment (already included in release requirements). If any test is
skipped/fails, do not declare the Windows worker verified. Do not remove
limits to make a test pass.

The existing full regression suite can be run in the development
environment. Afterwards restart the ordinary local release server and
manually import a fictional PDF. The special performance server does not
allow uploads. No schema update is required.

References:
https://learn.microsoft.com/en-us/windows/win32/api/jobapi2/nf-jobapi2-assignprocesstojobobject
https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information
https://docs.python.org/3/library/resource.html
https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html
