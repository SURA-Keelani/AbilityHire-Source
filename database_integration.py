"""Disposable local MySQL integration/recovery rehearsal. Never use real data.

Provision the two empty databases and scoped QA user in docs/DATABASE_RECOVERY.md.
No database is created/dropped by this program. No application .env is used
for the direct connections, and Flask's test configuration overrides DB settings.
"""
import argparse
import getpass
import hashlib
import re
import secrets
from pathlib import Path

from database_audit import REQUIRED_TABLES

SOURCE = "abilityhireqa"
RESTORED = "abilityhireqarestore"
QA_USER = "abilityhireqa"
SCHEMAS = frozenset((SOURCE, RESTORED))
ALLOWED = frozenset(("SELECT", "INSERT", "UPDATE", "DELETE", "CREATE",
                     "ALTER", "INDEX", "REFERENCES"))
ROOT = Path(__file__).resolve().parent


class CheckFailed(RuntimeError):
    pass


def require(condition, message):
    if not condition:
        raise CheckFailed(message)


def schema_statements(source):
    """Only vetted, unqualified CREATE TABLE statements; strip exact original USE."""
    cleaned = "\n".join(line for line in source.splitlines()
                        if not line.lstrip().startswith("--"))
    statements = []
    names = set()
    for part in cleaned.split(";"):
        sql = part.strip()
        if not sql:
            continue
        if sql in ("CREATE DATABASE IF NOT EXISTS abilityhire CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci",
                   "USE abilityhire"):
            continue
        match = re.match(r"CREATE TABLE (?:IF NOT EXISTS )?`?([a-z_]+)`?\s*\(", sql, re.I)
        require(match and match[1].lower() in REQUIRED_TABLES, "Unexpected schema statement")
        require(not re.search(r"\b(?:USE|DATABASE|SELECT|TRIGGER|DEFINER)\b|/\*|\b(?:abilityhire|mysql|sys|information_schema|performance_schema)`?\s*\.", sql, re.I),
                "Unsafe schema statement")
        references = re.findall(r"\bREFERENCES\s+`?([a-z_]+)`?\s*\(", sql, re.I)
        require(len(references) == len(re.findall(r"\bREFERENCES\b", sql, re.I))
                and all(name.lower() in REQUIRED_TABLES for name in references),
                "Unexpected foreign-key target")
        names.add(match[1].lower())
        statements.append(sql)
    require(names == REQUIRED_TABLES, "Schema is missing expected tables")
    return statements


def scoped_grants(grants):
    found = set()
    for grant in grants:
        if re.search(r"\bWITH\s+(?:GRANT|ADMIN)\s+OPTION\b", grant, re.I):
            return False
        match = re.match(r"^GRANT (.+?) ON (.+?) TO ", grant, re.I)
        if not match:
            return False
        privileges = {p.strip().upper() for p in match[1].split(",")}
        scope = match[2].replace("`", "")
        if scope == "*.*" and privileges == {"USAGE"}:
            continue
        if scope not in {name + ".*" for name in SCHEMAS} or not privileges or not privileges <= ALLOWED:
            return False
        if ALLOWED <= privileges:
            found.add(scope[:-2])
    return found == SCHEMAS


def connect(password, schema, port):
    import MySQLdb
    require(schema in SCHEMAS, "Only isolated QA schemas are permitted")
    conn = MySQLdb.connect(host="127.0.0.1", port=port, user=QA_USER,
                           passwd=password, db=schema, charset="utf8mb4",
                           connect_timeout=5)
    try:
        conn.autocommit(True)
        with conn.cursor() as cur:
            check_connection(cur, schema)
        return conn
    except Exception:
        conn.close()
        raise


def check_connection(cur, schema):
    cur.execute("SELECT DATABASE(), CURRENT_USER(), CURRENT_ROLE(), @@foreign_key_checks, @@unique_checks")
    db, user, role, fk, uq = cur.fetchone()
    require(db == schema and user == QA_USER + "@127.0.0.1" and role == "NONE",
            "Wrong schema or QA account")
    require(fk == 1 and uq == 1, "Constraint checks must be enabled")
    cur.execute("SHOW GRANTS FOR CURRENT_USER")
    require(scoped_grants([row[0] for row in cur.fetchall()]), "QA account has unexpected privileges")


def table_names(cur, schema):
    cur.execute("SELECT TABLE_NAME, TABLE_TYPE FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA=%s",
                (schema,))
    rows = cur.fetchall()
    require(all(kind == "BASE TABLE" for _, kind in rows), "Unexpected non-table object")
    return {name.lower() for name, _ in rows}


def check_tables(cur, schema):
    require(table_names(cur, schema) == REQUIRED_TABLES, "Missing or unexpected tables")
    cur.execute("SELECT ENGINE FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_SCHEMA=%s", (schema,))
    require(all(row[0] == "InnoDB" for row in cur.fetchall()), "Expected InnoDB tables")


def seed(conn):
    from werkzeug.security import generate_password_hash
    password = secrets.token_urlsafe(32)
    hashed = generate_password_hash(password)
    conn.begin()
    try:
        with conn.cursor() as cur:
            cur.execute("INSERT INTO jobseeker (seekerID,fname,lname,email,password,phoneNumber,city) VALUES (1,'QA','Seeker','qa-seeker@example.invalid',%s,'0000000001','Irbid')", (hashed,))
            for n in (1, 2):
                cur.execute("INSERT INTO jobpublisher (PublisherID,FName,LName,Email,Password,PhoneNumber,City) VALUES (%s,'QA','Publisher',%s,%s,%s,'Irbid')",
                            (n, f"qa-publisher-{n}@example.invalid", hashed, f"000000001{n}"))
                cur.execute("INSERT INTO job (JobID,PostingDate,Salary,City,Status,jobtitle,jobdescription,PublisherID) VALUES (%s,CURDATE(),500,'Irbid','Open',%s,'Fictional QA listing',%s)",
                            (n, f"QA Job {n}", n))
            cur.execute("INSERT INTO job_accommodations (jobID,feature) VALUES (1,'remote_work')")
            cur.execute("INSERT INTO favorites (user_id,job_id,role) VALUES (1,1,'seeker')")
            cur.execute("INSERT INTO admin_users (admin_id,username,password_hash) VALUES (1,'qa.admin',%s)", (hashed,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return password


def count(cur, table, where="", params=()):
    require(table in REQUIRED_TABLES, "Unexpected table")
    cur.execute("SELECT COUNT(*) FROM `" + table + "` " + where, params)
    return cur.fetchone()[0]


def constraint_tests(conn):
    import MySQLdb
    with conn.cursor() as cur:
        check_connection(cur, SOURCE)
        conn.begin()
        cur.execute("INSERT INTO job_accommodations (jobID,feature) VALUES (2,'qa_rollback')")
        conn.rollback()
        require(count(cur, "job_accommodations", "WHERE feature=%s", ("qa_rollback",)) == 0,
                "Transaction rollback did not remove row")
        print("PASS | Transaction rollback")
        cases = (
            ("INSERT INTO job_accommodations (jobID,feature) VALUES (2147483647,'qa_fk')", 1452, "Foreign key rejects orphan"),
            ("INSERT INTO favorites (user_id,job_id,role) VALUES (1,1,'seeker')", 1062, "Unique favorite rejects duplicate"),
        )
        for sql, code, label in cases:
            conn.begin()
            try:
                cur.execute(sql)
            except MySQLdb.IntegrityError as exc:
                require(exc.args[0] == code, "Unexpected constraint error")
            else:
                raise CheckFailed("Constraint unexpectedly accepted invalid input")
            finally:
                conn.rollback()
            print("PASS | " + label)


def form_token(client):
    result = client.get("/login")
    require(result.status_code == 200, "Login form unavailable")
    with client.session_transaction() as session:
        return session["_form_csrf"]


HEADERS = {"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"}


def login(app, email, password, role):
    client = app.test_client()
    result = client.post("/login", headers=HEADERS, data={
        "form_csrf": form_token(client), "email": email, "password": password})
    require(result.status_code == 302, "Login did not redirect")
    with client.session_transaction() as session:
        require(session.get("role") == role and session.get("account_session"), "Wrong login role")
    return client


def post(client, path, **data):
    return client.post(path, headers=HEADERS, data={"form_csrf": form_token(client), **data})


def route_tests(conn, qa_password, fixture_password, port):
    from website import create_app, mysql
    app = create_app({"TESTING": True, "SECURITY_TESTING": True,
                      "ABILITYHIRE_ENV": "local", "ABILITYHIRE_PROFILE": "development",
                      "VECTOR_MATCHING_ENABLED": False, "SESSION_COOKIE_SECURE": False,
                      "SECRET_KEY": secrets.token_hex(32), "MYSQL_HOST": "127.0.0.1",
                      "MYSQL_PORT": port, "MYSQL_USER": QA_USER, "MYSQL_PASSWORD": qa_password,
                      "MYSQL_DB": SOURCE})
    # Verify the actual Flask connection before issuing any request.
    with app.app_context():
        with mysql.connection.cursor() as cur:
            check_connection(cur, SOURCE)
    seeker = login(app, "qa-seeker@example.invalid", fixture_password, "seeker")
    owner = login(app, "qa-publisher-1@example.invalid", fixture_password, "publisher")
    other = login(app, "qa-publisher-2@example.invalid", fixture_password, "publisher")
    print("PASS | Real database login for three synthetic accounts")
    require(seeker.get("/publisherdashboard").status_code == 302
            and other.get("/my-applications").status_code == 302
            and seeker.get("/admin/").status_code == 403
            and owner.get("/admin/").status_code == 403, "Cross-role access not rejected")
    print("PASS | Cross-role dashboards and admin denied")
    require(post(seeker, "/apply_job", job_id="1").status_code == 302, "Application request failed")
    require(post(seeker, "/apply_job", job_id="1").status_code == 302, "Repeat application failed")
    with conn.cursor() as cur:
        require(count(cur, "applyto", "WHERE seekerID=1 AND jobID=1") == 1, "Expected exactly one application")
        require(count(cur, "notifications", "WHERE sender_id=1 AND receiver_id=1 AND job_id=1") == 1,
                "Expected exactly one notification")
    print("PASS | Application and notification commit; repeat prevented")
    require(post(other, "/delete_job", job_id="1").status_code == 302, "Delete request failed")
    require(post(other, "/edit_job/1", jobTitle="Wrong owner", jobDescription="QA",
                 city="Irbid", salary="500", status="Open").status_code == 302, "Edit request failed")
    with conn.cursor() as cur:
        cur.execute("SELECT jobtitle, PublisherID FROM job WHERE JobID=1")
        require(cur.fetchone() == ("QA Job 1", 1), "Cross-owner job changed")
    print("PASS | Cross-owner edit/delete cannot modify listing")
    for client in (other, owner):
        require(client.get("/applicants").status_code == 200, "Applicants page unavailable")
        with client.session_transaction() as session:
            token = session["tracking_token"]
        require(post(client, "/applicants/status", job_id="1", seeker_id="1",
                     status="under_review", tracking_token=token).status_code == 302,
                "Status submission failed")
        with conn.cursor() as cur:
            expected = 1 if client is owner else 0
            require(count(cur, "application_status_events", "WHERE jobID=1 AND seekerID=1 AND status='under_review'") == expected,
                    "Cross-owner protection or owner status commit failed")
    print("PASS | Cross-owner status denied; owner status persisted")
    # Admin authentication with a real synthetic row and dedicated form token.
    admin = app.test_client()
    require(admin.get("/admin/login").status_code == 200, "Admin login unavailable")
    with admin.session_transaction() as session:
        data = {"form_csrf": session["_form_csrf"], "admin_csrf": session["admin_csrf"],
                "username": "qa.admin", "password": fixture_password}
    require(admin.post("/admin/login", data=data, headers=HEADERS).status_code == 302
            and admin.get("/admin/").status_code == 200, "Admin authentication failed")
    with admin.session_transaction() as session:
        require(session.get("role") == "admin" and session.get("admin_id") == 1,
                "Wrong administrative identity")
    print("PASS | Admin authentication with separate role")


def fingerprint(cur, schema):
    check_connection(cur, schema)
    check_tables(cur, schema)
    result = {}
    for table in sorted(REQUIRED_TABLES):
        cur.execute("SHOW CREATE TABLE `" + table + "`")
        ddl = cur.fetchone()[1]
        cur.execute("SELECT * FROM `" + table + "` LIMIT 1001")
        rows = cur.fetchall()
        require(len(rows) <= 1000, "Too many rows for a fictional QA database")
        encoded = repr(sorted(repr(row) for row in rows)).encode("utf-8")
        result[table] = (ddl, len(rows), hashlib.sha256(encoded).hexdigest())
    return result


def prepare(source, restored, password, port):
    with source.cursor() as cur, restored.cursor() as target:
        require(not table_names(cur, SOURCE) and not table_names(target, RESTORED),
                "Both QA schemas must be empty; no existing tables will be modified")
        for sql in schema_statements((ROOT / "Database/schema.sql").read_text(encoding="utf-8")):
            cur.execute(sql)
        check_tables(cur, SOURCE)
    print("PASS | Isolated schema created (17 tables)")
    fixture = seed(source)
    print("PASS | Synthetic fixtures committed")
    constraint_tests(source)
    route_tests(source, password, fixture, port)
    print("Summary: Database integration checks passed.")
    print("Restore target remains empty. Proceed with documented backup and recovery rehearsal.")


def verify(source, restored):
    with source.cursor() as cur, restored.cursor() as target:
        original = fingerprint(cur, SOURCE)
        recovered = fingerprint(target, RESTORED)
    require(original["applyto"][1] == 1 and original["application_status_events"][1] == 1,
            "Source does not contain the completed integration fixtures")
    require(original == recovered, "Restored schema or table contents differ")
    print("PASS | 17 restored table definitions match")
    print("PASS | 17 row counts and content hashes match")
    print("PASS | Application and tracking fixtures recovered")
    print("Summary: Synthetic backup/restore verification passed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "check-target", "verify"))
    parser.add_argument("--port", type=int, default=3306)
    args = parser.parse_args()
    source = restored = None
    try:
        password = getpass.getpass("Dedicated QA MySQL password (not root): ")
        source = connect(password, SOURCE, args.port)
        restored = connect(password, RESTORED, args.port)
        if args.phase == "prepare":
            prepare(source, restored, password, args.port)
        elif args.phase == "check-target":
            with source.cursor() as cur, restored.cursor() as target:
                check_tables(cur, SOURCE)
                require(not table_names(target, RESTORED), "Restore target is not empty")
            print("PASS | QA source complete; restore target empty")
        else:
            verify(source, restored)
        return 0
    except CheckFailed as exc:
        # Only our own bounded diagnostics, not SQL or credentials.
        print("FAIL | " + str(exc))
        return 1
    except Exception as exc:
        print("FAIL | " + type(exc).__name__ + " (check QA provisioning, prerequisites and local DB)")
        return 1
    finally:
        for conn in (source, restored):
            if conn is not None:
                conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
