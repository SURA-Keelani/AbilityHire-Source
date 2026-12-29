# Database integration and backup/recovery — local synthetic rehearsal

This exercise uses only **abilityhireqa** and **abilityhireqarestore**.
Do not point scripts or client commands at the original AbilityHire
database. Do not use real accounts, CVs, or production dumps. No production
backup or migration is performed. The tests use the actual MySQL 8 schema
and Flask handlers, not a mock. The checked-in clean schema is reconstructed;
this is not a test of migration from the historic private installation.

## 1. Provision one time as a local database administrator

Open MySQL from the Windows PowerShell terminal:
```powershell
& "C:\Program Files\MySQL\MySQL Server 8.4\bin\mysql.exe" -u root -p
```

Run these SQL statements **inside mysql>**, one at a time. If any object
already exists, stop; do not drop it, reset its password, or reuse it
without checking its contents and grants. No privileges on the original
database are granted to the QA account.

```sql
CREATE DATABASE abilityhireqa CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE DATABASE abilityhireqarestore CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
CREATE USER 'abilityhireqa'@'127.0.0.1' IDENTIFIED BY RANDOM PASSWORD;
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES ON abilityhireqa.* TO 'abilityhireqa'@'127.0.0.1';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, ALTER, INDEX, REFERENCES ON abilityhireqarestore.* TO 'abilityhireqa'@'127.0.0.1';
EXIT;
```

Keep the generated QA password privately; do not screenshot, commit,
or send it. The administrator is not the application's runtime account.

## 2. Prepare and run actual integration tests

From the repository root, in PowerShell (not mysql>):
```powershell
$env:ABILITYHIRE_ENV = "local"
$env:ABILITYHIRE_PROFILE = "development"
.\.venv\Scripts\python.exe database_integration.py prepare
```
Enter the dedicated QA password (not root). The script verifies exact
database names, account, role, grants, FK/unique checks, and empty
schemas before creating tables. It creates synthetic fixtures, then
tests actual rollback, FK/unique enforcement, login and account roles,
application/notification persistence, repeat application, cross-owner
edit/delete/status update, owner status write and administrator login.
No live server is necessary. The test account is never added to the
application's .env. The source schemas are intentionally retained; a
second prepare will refuse to overwrite them.

If a check fails, stop and review. A failure may leave partial synthetic
fixtures. Do not run destructive reset commands automatically.

## 3. Create a logical backup (Windows, dedicated QA account only)

Same PowerShell terminal, after a successful prepare:
```powershell
.\.venv\Scripts\python.exe database_integration.py check-target
```
Proceed only if PASS. Choose a folder outside the repo, and keep the
actual file private even though it contains only test data.
```powershell
$bin = "C:\Program Files\MySQL\MySQL Server 8.4\bin"
$folder = Join-Path $env:LOCALAPPDATA "AbilityHire-QA"
New-Item -ItemType Directory -Force -Path $folder | Out-Null
$backup = Join-Path $folder ("abilityhireqa-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".sql")
& "$bin\mysqldump.exe" --no-defaults --host=127.0.0.1 --port=3306 --protocol=TCP --user=abilityhireqa --password --single-transaction --no-tablespaces --set-gtid-purged=OFF --skip-add-drop-table --skip-add-locks --skip-disable-keys --skip-lock-tables --skip-triggers --result-file="$backup" abilityhireqa
if ($LASTEXITCODE -ne 0) { throw "Backup failed; do not restore a partial dump." }
Get-FileHash -Algorithm SHA256 -LiteralPath $backup
```

No --databases or --all-databases, so the SQL does not recreate or
select the source database. Use --result-file rather than PowerShell
text redirection. Do not modify the source after dumping it.

## 4. Restore into the empty target and verify

Use the same terminal so $backup and $bin are still set. Confirm the
target is empty again with check-target above; do not restore over
existing data. Then:
```powershell
$sourcePath = $backup.Replace('\', '/')
& "$bin\mysql.exe" --no-defaults --host=127.0.0.1 --port=3306 --protocol=TCP --user=abilityhireqa --password --database=abilityhireqarestore --execute="SOURCE $sourcePath"
if ($LASTEXITCODE -ne 0) { throw "Restore failed; stop and review." }
.\.venv\Scripts\python.exe database_integration.py verify
```

Expected: table definitions, row counts and SHA-256 content fingerprints
match for all 17 tables; application/tracking fixture data exists.
The file hash alone does not prove recoverability. The verify phase is
read-only, aside from session-level connection configuration. No real
application data is compared. Keep the backup local and remove the
synthetic schemas/account later only after explicit review.

## Remaining production gates

This is a local, single-server, clean-schema logical recovery rehearsal.
It does not prove migration compatibility, concurrent-write behavior,
off-host recovery, production RPO/RTO, point-in-time recovery, encryption,
backup retention or disaster resilience. Before release choose encrypted
off-host storage, least-privilege separate backup/restore identities,
retention/rotation, monitoring and measured restore drills on staging.
Real backups may contain sensitive account/session data; never upload
them to GitHub or chat. Official documentation:
https://dev.mysql.com/doc/refman/8.4/en/mysqldump.html
https://dev.mysql.com/doc/refman/8.4/en/reloading-sql-format-backups.html
