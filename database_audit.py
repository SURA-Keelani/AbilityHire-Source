"""Read-only MySQL metadata audit using the application's existing credentials.

No account names, grants, private rows, connection settings or raw errors are
printed. The runtime account is never granted new privileges by this script.
"""
import re
from collections import defaultdict

REQUIRED_TABLES = frozenset((
    "jobseeker", "jobpublisher", "job", "applyto", "favorites", "notifications",
    "user_settings", "accessible_locations", "password_resets", "job_accommodations",
    "application_status_events", "admin_users", "job_moderation", "job_reports",
    "admin_audit_events", "pending_registrations", "account_sessions",
))
UNIQUE_KEYS = {
    "jobseeker": ("email",), "jobpublisher": ("email",),
    "favorites": ("user_id", "job_id", "role"),
    "password_resets": ("token",), "job_accommodations": ("jobid", "feature"),
    "admin_users": ("username",), "job_moderation": ("jobid",),
    "job_reports": ("seekerid", "jobid"), "pending_registrations": ("token_digest",),
    "account_sessions": ("token_digest",),
}
INDEX_PREFIXES = (
    ("pending_registrations", ("expires_at",)),
    ("account_sessions", ("expires_at",)),
    ("account_sessions", ("role", "user_id")),
    ("application_status_events", ("seekerid", "jobid", "eventid")),
    ("application_status_events", ("seekerid", "read_at")),
    ("job_reports", ("reviewed_at", "created_at")),
    ("admin_audit_events", ("created_at",)),
)
FOREIGN_KEYS = frozenset((
    ("job", "publisherid", "jobpublisher", "publisherid"),
    ("applyto", "seekerid", "jobseeker", "seekerid"),
    ("applyto", "jobid", "job", "jobid"),
    ("favorites", "job_id", "job", "jobid"),
    ("notifications", "sender_id", "jobseeker", "seekerid"),
    ("notifications", "receiver_id", "jobpublisher", "publisherid"),
    ("notifications", "job_id", "job", "jobid"),
    ("user_settings", "seeker_id", "jobseeker", "seekerid"),
    ("user_settings", "publisher_id", "jobpublisher", "publisherid"),
    ("job_accommodations", "jobid", "job", "jobid"),
    ("application_status_events", "seekerid", "jobseeker", "seekerid"),
    ("application_status_events", "jobid", "job", "jobid"),
    ("job_moderation", "jobid", "job", "jobid"),
    ("job_reports", "seekerid", "jobseeker", "seekerid"),
    ("job_reports", "jobid", "job", "jobid"),
    ("job_reports", "reviewed_by", "admin_users", "admin_id"),
    ("admin_audit_events", "admin_id", "admin_users", "admin_id"),
))
DML = frozenset(("SELECT", "INSERT", "UPDATE", "DELETE"))


def grant_status(grants, schema, role):
    """Conservative direct-grant review, not a complete MySQL role resolver."""
    unsafe, unknown, found_dml = False, role != "NONE", False
    # Schema/table-level DML only. Non-simple identifiers and wildcard schema
    # names need manual review rather than optimistic parsing.
    if not re.fullmatch(r"[A-Za-z0-9]+", schema or ""):
        return "REVIEW"
    for grant in grants:
        line = grant.strip()
        if re.search(r"\bWITH\s+(?:GRANT|ADMIN)\s+OPTION\b", line, re.I):
            unsafe = True
            continue
        match = re.match(r"^GRANT (.+?) ON (.+?) TO ", line, re.I)
        if not match:
            unknown = True
            continue
        privileges = {part.strip().upper() for part in match[1].split(",")}
        scope = match[2].replace("`", "")
        if privileges == {"USAGE"} and scope == "*.*":
            continue
        if not privileges or not privileges <= DML:
            unsafe = True
            continue
        parts = scope.split(".")
        if len(parts) != 2 or parts[0] != schema or (
            parts[1] != "*" and parts[1] not in REQUIRED_TABLES
        ):
            unsafe = True
            continue
        found_dml = True
    if unsafe:
        return "FAIL"
    return "REVIEW" if unknown or not found_dml else "PASS"


def index_findings(rows):
    """Check visible, full-column indexes by actual ordered column list."""
    indexes = defaultdict(list)
    for table, name, non_unique, position, column, sub_part, visible in rows:
        indexes[(table.lower(), name, int(non_unique))].append(
            (int(position), column.lower() if column else None, sub_part, visible))
    usable = []
    for (table, _, non_unique), parts in indexes.items():
        sorted_parts = sorted(parts)
        if not all(column is not None and sub is None and vis == "YES"
                   for _, column, sub, vis in sorted_parts):
            continue
        usable.append((table, non_unique, tuple(p[1] for p in sorted_parts)))
    missing_unique = [table + "." + ",".join(columns)
                      for table, columns in UNIQUE_KEYS.items()
                      if (table, 0, columns) not in usable]
    missing_indexes = [table + "." + ",".join(columns)
                       for table, columns in INDEX_PREFIXES
                       if not any(t == table and cols[:len(columns)] == columns
                                  for t, _, cols in usable)]
    return missing_unique, missing_indexes


def inspect_database(cursor, expected_schema, host):
    """Only read metadata; no statements touch application rows."""
    cursor.execute("SELECT CURRENT_USER(), DATABASE(), CURRENT_ROLE(), "
                   "@@SESSION.foreign_key_checks, @@SESSION.unique_checks, @@SESSION.sql_mode")
    account, schema, role, foreign_checks, unique_checks, mode = cursor.fetchone()
    cursor.execute("SHOW GRANTS FOR CURRENT_USER")
    privileges = grant_status([row[0] for row in cursor.fetchall()], schema, role)
    cursor.execute("SELECT TABLE_NAME, ENGINE, TABLE_COLLATION FROM INFORMATION_SCHEMA.TABLES "
                   "WHERE TABLE_SCHEMA=%s AND TABLE_TYPE='BASE TABLE'", (schema,))
    tables = {name.lower(): (engine, collation) for name, engine, collation in cursor.fetchall()}
    missing = REQUIRED_TABLES - tables.keys()
    engines = sorted(name for name in REQUIRED_TABLES & tables.keys()
                     if tables[name][0] != "InnoDB")
    collations = sorted(name for name in REQUIRED_TABLES & tables.keys()
                        if not (tables[name][1] or "").startswith("utf8mb4_"))

    cursor.execute("SELECT TABLE_NAME, INDEX_NAME, NON_UNIQUE, SEQ_IN_INDEX, "
                   "COLUMN_NAME, SUB_PART, IS_VISIBLE FROM INFORMATION_SCHEMA.STATISTICS "
                   "WHERE TABLE_SCHEMA=%s", (schema,))
    missing_unique, missing_indexes = index_findings(cursor.fetchall())
    cursor.execute("SELECT TABLE_NAME, COLUMN_NAME, REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME "
                   "FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE "
                   "WHERE TABLE_SCHEMA=%s AND REFERENCED_TABLE_SCHEMA=%s", (schema, schema))
    fk_rows = {tuple(value.lower() for value in row) for row in cursor.fetchall()}
    missing_fk = FOREIGN_KEYS - fk_rows
    cursor.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
    ssl = cursor.fetchone()
    encrypted = bool(ssl and ssl[1])
    local = host in ("127.0.0.1", "localhost", "::1")

    def row(ok, label, detail="", severity="FAIL"):
        return ("PASS" if ok else severity, label, detail if not ok else "")

    return [
        row(bool(account and account.rsplit("@", 1)[0].lower() != "root"),
            "Non-root application account"),
        row(schema == expected_schema, "Expected database selected"),
        (privileges, "Direct privileges restricted to schema DML",
         "" if privileges == "PASS" else "Excess privilege or unverified role/scope; review with DBA"),
        row(bool(foreign_checks and unique_checks), "Foreign-key and unique checks enabled"),
        row(bool({"STRICT_TRANS_TABLES", "STRICT_ALL_TABLES"} & set((mode or "").split(","))),
            "Strict SQL mode", "Review server SQL mode", "REVIEW"),
        row(not missing, "Required tables (%s/%s)" % (len(REQUIRED_TABLES)-len(missing), len(REQUIRED_TABLES)),
            ", ".join(sorted(missing))),
        row(not missing and not engines, "InnoDB storage engines", ", ".join(engines)),
        row(not missing and not collations, "utf8mb4 table collations", ", ".join(collations), "REVIEW"),
        row(not missing_unique, "Critical unique keys", "; ".join(missing_unique)),
        row(not missing_indexes, "Expected operational indexes", "; ".join(missing_indexes), "REVIEW"),
        row(not missing_fk, "Expected foreign-key references",
            "; ".join(".".join(item) for item in sorted(missing_fk))),
        ("PASS" if encrypted else ("REVIEW" if local else "FAIL"),
         "Database transport encryption",
         "TLS in use; certificate verification still needs review" if encrypted
         else ("Local connection without TLS; not acceptable for remote DB" if local else "Remote connection has no TLS")),
    ]


def main():
    try:
        from website import create_app, mysql
        app = create_app()
        with app.app_context():
            connection = mysql.connection
            cursor = connection.cursor()
            try:
                cursor.execute("START TRANSACTION READ ONLY")
                results = inspect_database(cursor, app.config["MYSQL_DB"], app.config["MYSQL_HOST"])
            finally:
                try:
                    connection.rollback()
                finally:
                    cursor.close()
    except Exception:
        print("FAIL | Metadata audit could not complete. Check database connectivity, compatible MySQL 8 schema and permissions.")
        return 1
    for status, label, detail in results:
        print(f"{status:6} | {label}" + (f" — {detail}" if detail else ""))
    counts = {status: sum(item[0] == status for item in results) for status in ("PASS", "REVIEW", "FAIL")}
    print(f"Summary: {counts['PASS']} PASS, {counts['REVIEW']} REVIEW, {counts['FAIL']} FAIL")
    print("Read-only metadata audit; no application records read or modified. Backup/restore and transactional tests are separate.")
    return 1 if counts["FAIL"] else (2 if counts["REVIEW"] else 0)


if __name__ == "__main__":
    raise SystemExit(main())
