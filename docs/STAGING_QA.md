# Local HTTPS staging rehearsal (not a public deployment)

This is a disposable Windows/loopback rehearsal for the current release. It uses a real Caddy reverse proxy, Waitress configured as the trusted local upstream, the application's production configuration and the previously seeded **abilityhireqa** database. All listeners bind to 127.0.0.1. The reserved name abilityhire.test is used only for local SNI/Host; no DNS or hosts-file changes. Caddy issues an internal TLS certificate without installing its CA into the system/browser trust store. The Python audit verifies that CA and the hostname, with no insecure certificate bypass. Never distribute the CA private key or add it to the repository.

## Setup

Complete the synthetic DB integration rehearsal first, stop previous QA services, ensure loopback ports 80, 443 and 5009 are available (do not disable firewall or terminate unrelated processes), and use the clean .venv-release.

Install Caddy from its official download or the Windows package manager. Verify:

```powershell
winget install --id CaddyServer.Caddy -e
caddy version
```

Restart VS Code if PATH has not refreshed. Do not grant firewall access to other machines.

Terminal 1 (project folder):

```powershell
.\.venv-release\Scripts\python.exe staging_qa.py
```

Enter only the existing dedicated QA DB password. A startup guard checks the exact synthetic fixtures and scoped account. The staging process creates a random ephemeral signing key, explicitly turns off email and map credentials, uses production cookie/origin policies, and never changes .env. No new database or real accounts. Only the selected public GET routes and CSRF-protected fictional lexical matching are allowed. Production PDF hold remains in effect; no actual PDF submitted.

Terminal 2:

```powershell
$env:ABILITYHIRE_STAGING_STATE = (Join-Path $env:LOCALAPPDATA "AbilityHire-Staging\caddy").Replace('\', '/')
New-Item -ItemType Directory -Force -Path $env:ABILITYHIRE_STAGING_STATE | Out-Null
caddy validate --config .\deploy\staging\Caddyfile --adapter caddyfile
caddy run --config .\deploy\staging\Caddyfile --adapter caddyfile
```

The Caddy storage directory contains local private key material. Keep it private. No OS-wide CA installation is performed. Admin API off; HTTP redirects to HTTPS, HTTPS supplies trusted protocol/client headers and preserves the canonical Host. The trusted loopback assumption does not defend against an attacker already running on the same host; do not expose backend port 5009 or treat direct local spoofing as an external security test.

Terminal 3:

```powershell
$ca = Join-Path $env:LOCALAPPDATA "AbilityHire-Staging\caddy\pki\authorities\local\root.crt"
.\.venv-release\Scripts\python.exe staging_audit.py --ca "$ca"
```

Wait for Caddy to issue its local certificate. Expected 14 PASS / 0 FAIL. The audit verifies certificate trust and SNI, canonical redirect/Host, trusted forwarding, direct plain HTTP rejection, both HTTPS health probes, release-only selector, security headers, cookie flags, valid and invalid CSRF, fictional matching, and the PDF hold. It never prints cookies or secrets and does not send requests outside loopback. If a check fails, investigate; no use of --insecure or skipping certificate verification.

Stop the Caddy and backend terminals with Ctrl+C when finished. Do not publish the local CA or QA data. Real staging still requires a chosen host, public DNS/TLS or restricted private access, separate least-privilege DB and migration accounts, TLS for remote DB connections, durable secret storage, reverse-proxy access log controls, external monitoring, representative workload and rollback verification. This is not production deployment approval.

## Change workflow

GitHub's UI reported that branch protection would not be enforced for this private repository under the current plan. Use a feature branch and review the aggregate Release quality gate on a pull request before manually merging into refactor/abilityhire-foundation. No claim that direct pushes are blocked.
