# Project demo and showcase

Use real AbilityHire page renders with the already prepared synthetic fixtures.
Do not expose real accounts, screen-record passwords or publish the private
repository. The capture helper does not provision anything, create real users,
record browser credentials, produce a video or upload images.

## Prerequisites

Use the existing clean .venv-release, local MySQL QA schema and dedicated
QA password from [Database recovery](DATABASE_RECOVERY.md). Use only the
synthetic fixture records, including the read-only authenticated QA sessions.
Chrome, Node.js and the local Playwright setup from
[Accessibility QA](ACCESSIBILITY_QA.md) must already be available.
No new third-party package is installed by the capture helper.

Keep the normal application server stopped and confirm QA ports are available.
Do not disable the firewall or expose the QA servers to another machine.

## Phase 1 — public showcase

Terminal 1 (PowerShell, project root):

```powershell
.\.venv-release\Scripts\python.exe accessibility_qa.py --port 5006
```

Enter the dedicated QA MySQL password, not root. Keep the server running.
In Terminal 2:

```powershell
node .\showcase_capture.cjs public 5006
```

The capture requires the dedicated public QA marker and only permits local
same-origin GET or the fixed fictional keyword matching POST (Python, SQL).
No account creation, login, uploads, external map iframe or remote requests.
Expected seven PNGs:

| File | Scene |
| --- | --- |
| 01-home-en.png | English landing page |
| 02-home-ar.png | Arabic landing page |
| 03-home-mobile.png | Mobile viewport |
| 04-job-board.png | Synthetic job board |
| 05-accessibility-settings.png | Expanded settings panel |
| 06-keyword-results.png | Clearly labeled fictional keyword matches |
| 07-map-list.png | Text-based accessibility map/list |

Review the images before sharing; only actual page pixels are captured, not
the browser address bar or terminal. After capture, stop Terminal 1 using Ctrl+C.

## Phase 2 — authenticated showcase

Start the separate existing read-only authenticated harness in Terminal 1:

```powershell
.\.venv-release\Scripts\python.exe authenticated_accessibility_qa.py --port 5007
```

Enter the same QA password. This server verifies the QA identities, creates
temporary role sessions, and blocks all POST. In Terminal 2:

```powershell
node .\showcase_capture.cjs authenticated 5007
```

Expected three PNGs:

| File | Scene |
| --- | --- |
| 08-seeker-dashboard.png | Fictional job seeker dashboard |
| 09-employer-dashboard.png | Fictional publisher dashboard |
| 10-admin-dashboard.png | Temporary QA administrator dashboard |

The helper verifies the exact authenticated marker and unexpired session
bundle, opens separate isolated browser contexts and blocks non-GET/external
requests. The session bundle stays in the existing private QA tool directory,
not the output directory. Never send its contents or screenshots of tokens.
Stop Terminal 1 using Ctrl+C, and confirm
`PASS | Temporary QA sessions removed`. If cleanup fails, do not restart
blindly; follow the authenticated QA guide.

## Output and privacy review

Both captures create separate unique folders below
`%LOCALAPPDATA%\AbilityHire-Showcase`. Each successful run prints its path,
count, and a manifest containing only PNG filenames, captions and SHA256
file fingerprints. Existing images are not overwritten. The helper rejects
unexpected email domains in readable page text, errors, redirects and wrong
QA markers, but cannot independently guarantee no sensitive pixels. Review
every PNG for names, emails, account identifiers, private data or unintended
content, and redact or discard questionable images before sharing. A partial
failed capture is not a successful showcase. Do not commit raw QA captures,
bundle files or operational logs to Git.

Open the parent folder:

```powershell
explorer.exe (Join-Path $env:LOCALAPPDATA "AbilityHire-Showcase")
```

The expected total is 10 PNGs across both successful runs. Send only the
reviewed PNGs intended for portfolio use, not the full directory or manifest
if it contains information you wish to keep private. Screenshot capturing
is not a new accessibility or functionality certification.

## Optional 75-second video storyboard

Create a short narrated or silent screen recording from the reviewed footage
or PNGs. Use the actual app rather than invented product imagery; avoid
terminal/credential screens, show only synthetic data, and label the project
as a locally validated prototype.

| Time | Visual | Suggested narration/caption |
| --- | --- | --- |
| 0–8 sec | English landing page | AbilityHire — accessible employment discovery |
| 8–18 sec | Arabic and mobile views | A bilingual and responsive experience |
| 18–28 sec | Accessibility settings | User-controlled display and keyboard-friendly navigation |
| 28–43 sec | Actual fictional matching result | Explainable text relevance and matched skills — not a hiring decision |
| 43–55 sec | Seeker and employer dashboards | Job search, application tracking and manual applicant review |
| 55–65 sec | Admin dashboard / accessibility list | Role-scoped moderation and employer-reported accommodations |
| 65–75 sec | Evidence and end card | 233 Python + 8 Node tests passed on documented CI; 14 local HTTPS checks; private local prototype |

For a performance slide, use the actual small local benchmark values in
[QA results](QA_RESULTS.md), acknowledging the sample size and startup
warm-up. For narration, state that local semantic matching and the separate
experimental vector path exist; the screenshots show keyword mode, not
live semantic/vector inference. No actual account submission or admin
mutation is demonstrated by these read-only renders.

See [portfolio case study](PORTFOLIO_CASE_STUDY.md) for the narrative.
