# Accessibility QA (WCAG 2.2 A/AA baseline)

The release target is WCAG 2.2 Level AA; this rehearsal is not a declaration of conformance. It uses local Chrome, Playwright and axe-core. It does not require internet requests from the tested pages or any real user accounts.

## Windows rehearsal

From the repository folder, with the existing release virtual environment and the isolated database fixtures from DATABASE_RECOVERY.md:

```powershell
.\.venv-release\Scripts\python.exe accessibility_qa.py --port 5006
```

Enter the dedicated QA MySQL password, not root or the application password. Keep this terminal open. The server verifies the QA schema/account and fixture listings and binds only to loopback. It permits public-page reads and fictional lexical matching, not account changes or uploads. Do not use production data.

In another terminal, with Node.js 20+ recommended and Google Chrome installed:

```powershell
node --version
npm --version
$env:ABILITYHIRE_A11Y_DIR = Join-Path $env:LOCALAPPDATA "AbilityHire-A11y"
New-Item -ItemType Directory -Force -Path $env:ABILITYHIRE_A11Y_DIR | Out-Null
npm install --prefix "$env:ABILITYHIRE_A11Y_DIR" --no-save --ignore-scripts playwright axe-core@4.11.0
node .\accessibility_audit.cjs 5006
```

The tools are installed outside the repository and Python release environment. The browser context is temporary. External browser requests are blocked (including third-party map content). Stop the QA server with Ctrl+C when done.

## Results and scope

- Ten public routes in English and Arabic: WCAG-tagged axe rules, document language/direction/landmarks, and horizontal reflow at 320 CSS pixels.
- Keyboard skip link, accessibility panel open/close and focus return, contrast preference, 200% text and spacing preferences, persistence and reset; fictional keyword matching results.
- PASS means the particular automated check passed, not that the page conforms to WCAG. FAIL means a detected violation or a failed assertion. REVIEW means axe needs human judgment. Investigate every result; do not suppress findings simply to get a green report. Exit codes: 0 no findings, 1 failed check or runtime failure, 2 review required.
- Report rule IDs and target selectors, not raw HTML, credentials or real CVs.

## Manual follow-up before any conformance claim

Use synthetic data on a separate QA deployment suitable for authenticated testing. Document page, language, browser/assistive technology, criterion, evidence, outcome and remediation.

- Navigate all interactive elements with Tab, Shift+Tab, Enter, Space and Escape; check logical order, visible and unobscured focus, no traps, usable targets and modal focus restoration.
- Use NVDA with Chrome in both languages: headings, landmarks, labels, accessible names, reading order, form instructions/errors, and announcement of status/results; test right-to-left and mixed-language text.
- Check browser zoom at 200% and 400% (including 320 CSS-pixel reflow), text customization (1.5 line height, 2em paragraph spacing, .12em letter spacing and .16em word spacing), no clipping or loss of functionality. The built-in text control and automated scroll-width check alone are insufficient.
- Verify text and non-text contrast, hover/focus states, link identification, reduced motion and target size with human judgment where needed.
- Test seeker, employer and administrator flows with dedicated QA accounts, including real keyboard form submission, validation, messages, application workflow and authenticated pages. No production accounts or CVs.
- Review map controls, equivalent text/list access, third-party content and any later-enabled uploads separately.
- Recheck changed pages and perform complete-process evaluation on the actual HTTPS staging deployment.

References: https://www.w3.org/TR/WCAG22/ and https://playwright.dev/docs/accessibility-testing .

### Supplemental contrast evidence

For every axe color-contrast incomplete target, the audit prints the computed CSS foreground/background and contrast ratio where a flat opaque pair is resolvable. `MEETS` and `BELOW` refer only to that pair; `VISUAL` means the pair cannot be resolved conservatively. This diagnostic does not replace visual inspection of rendered backgrounds, overlapping content, decorative symbols, or hover/focus states and never converts an axe REVIEW to PASS. Inspect below-threshold meaningful content and document the visual review before closing findings.

## Authenticated pages (separate read-only rehearsal)

After the synthetic fixtures are prepared, stop the public QA server (Ctrl+C). Run:

```powershell
.\.venv-release\Scripts\python.exe authenticated_accessibility_qa.py --port 5007
```

Enter the dedicated QA database password. The harness checks the exact synthetic seeker, publishers, listings and admin identities. It creates two temporary DB-backed account sessions plus a temporary QA administrator with an unrecoverable random password and bounded session expiry. It writes a session bundle under the local a11y tools directory, not the repository, and does not print session cookies. No existing passwords are changed. The application is not in testing mode; ordinary DB-backed session validation remains enabled. This is a session-rendering test, not a credential-login test (covered separately by database integration).

Run in an additional terminal:

```powershell
node .\authenticated_accessibility_audit.cjs 5007
```

The 16 role/route combinations (32 localized renders) cover seeker dashboard, applications, favorites, account/profile edit, notifications/settings; employer dashboard, job management/create/edit UI, applicants, account/profile edit, notifications/settings; administrator dashboard. Check WCAG-tagged axe rules, 320px page reflow, document language/landmarks, and keyboard skip/focus. An optional `--manual` switch opens Chrome and keeps three role-specific browser contexts open after the automated checks for manual navigation, screen-reader and zoom checks. Browser requests are local GET only, and the server additionally allows only selected paths and opens read-only transactions for page requests. No mutations, form submission, external map, or upload are tested.

Close browser contexts, then stop the QA server with Ctrl+C and check for `PASS | Temporary QA sessions removed`. Normal shutdown removes the exact temporary database rows and local cookie bundle. If the process is forcibly killed, it cannot guarantee cleanup; do not rerun blindly, report the interruption and review only the temporary QA identities with the DBA. No real accounts or production databases are supported. Results do not certify WCAG conformance.
