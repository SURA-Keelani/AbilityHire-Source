"""Local authenticated accessibility rehearsal; never import into production."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path
import secrets
import time

from accessibility_qa import HOST, PAGES, STATIC

PORT = 5007
MARKER = "/__qa_authenticated_accessibility"
ROLE_PAGES = {
    "seeker": ("/seekerdashboard", "/my-applications", "/favorites", "/profile",
               "/editprofile", "/notifications", "/setting"),
    "publisher": ("/publisherdashboard", "/postjobs", "/edit_job/1", "/applicants",
                  "/publisherprofile", "/editpublisherprofile", "/notifications", "/setting"),
    "admin": ("/admin/",),
}
ALLOWED = PAGES | STATIC | {MARKER, "/notifications/count", "/user_training"} | frozenset(
    path for pages in ROLE_PAGES.values() for path in pages)


def permits(method, path):
    return method == "GET" and path in ALLOWED


def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def fixture_check(cur):
    expected = (
        ("SELECT seekerID,email FROM jobseeker ORDER BY seekerID", ((1, "qa-seeker@example.invalid"),)),
        ("SELECT publisherID,email FROM jobpublisher ORDER BY publisherID",
         ((1, "qa-publisher-1@example.invalid"), (2, "qa-publisher-2@example.invalid"))),
        ("SELECT jobID,jobtitle,publisherID FROM job ORDER BY jobID",
         ((1, "QA Job 1", 1), (2, "QA Job 2", 2))),
        ("SELECT admin_id,username FROM admin_users ORDER BY admin_id", ((1, "qa.admin"),)),
    )
    for query, rows in expected:
        cur.execute(query)
        if tuple(cur.fetchall()) != rows:
            raise RuntimeError("Expected isolated synthetic QA fixtures only")


def serve(port):
    from database_integration import SOURCE, QA_USER, connect, check_connection, check_tables
    from flask import abort, jsonify, request
    from waitress import serve as waitress_serve
    from werkzeug.security import generate_password_hash
    from website import create_app, mysql

    os.environ.update(ABILITYHIRE_ENV="local", ABILITYHIRE_PROFILE="release",
                      HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    password = getpass.getpass("Dedicated QA MySQL password (not root): ")
    run_id = secrets.token_hex(16)
    output = Path(os.getenv("ABILITYHIRE_A11Y_DIR") or
                  Path(os.getenv("LOCALAPPDATA") or Path.home()) / "AbilityHire-A11y")
    output.mkdir(parents=True, exist_ok=True)
    bundle = output / ("auth-" + run_id + ".json")
    app = create_app({"MYSQL_HOST": HOST, "MYSQL_PORT": 3306, "MYSQL_DB": SOURCE,
                      "MYSQL_USER": QA_USER, "MYSQL_PASSWORD": password,
                      "SECRET_KEY": secrets.token_hex(32), "SESSION_COOKIE_SECURE": False,
                      "SESSION_COOKIE_NAME": "abilityhire_auth_qa", "PUBLIC_BASE_URL": "",
                      "VECTOR_MATCHING_ENABLED": False})
    conn = connect(password, SOURCE, 3306)
    tokens = {role: secrets.token_urlsafe(32) for role in ROLE_PAGES}
    admin_id = -(1000000 + secrets.randbelow(1000000000))
    admin_name = "qa.a11y." + run_id[:16]
    committed = False
    try:
        with conn.cursor() as cur:
            check_tables(cur, SOURCE)
            fixture_check(cur)
        with app.app_context():
            with mysql.connection.cursor() as cur:
                check_connection(cur, SOURCE)
        conn.begin()
        with conn.cursor() as cur:
            for role in ("seeker", "publisher"):
                cur.execute("INSERT INTO account_sessions (token_digest,role,user_id,expires_at) "
                            "VALUES (%s,%s,1,DATE_ADD(UTC_TIMESTAMP(),INTERVAL 60 MINUTE))",
                            (digest(tokens[role]), role))
            cur.execute("INSERT INTO admin_users (admin_id,username,password_hash,session_digest,session_until) "
                        "VALUES (%s,%s,%s,%s,DATE_ADD(UTC_TIMESTAMP(),INTERVAL 60 MINUTE))",
                        (admin_id, admin_name, generate_password_hash(secrets.token_urlsafe(32)),
                         digest(tokens["admin"])))
        conn.commit()
        committed = True
        serializer = app.session_interface.get_signing_serializer(app)
        values = {role: serializer.dumps({"role": role, "user_id": 1,
                    "account_session": tokens[role], "_permanent": True, "site_locale": "en"})
                  for role in ("seeker", "publisher")}
        values["admin"] = serializer.dumps({"role": "admin", "admin_id": admin_id,
                      "admin_session": tokens["admin"], "admin_csrf": secrets.token_urlsafe(32),
                      "site_locale": "en"})
        # Browser cookies are temporary, local, scoped to this server's unique
        # signing key. Never print them or place them in the repository.
        fd = os.open(bundle, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump({"run": run_id, "port": port, "expires": int(time.time()) + 3300,
                       "cookie": app.config["SESSION_COOKIE_NAME"], "values": values}, handle)

        @app.get(MARKER)
        def marker():
            return jsonify(status="qa-auth-accessibility-v1", schema=SOURCE, run=run_id)

        @app.before_request
        def guard():
            if request.host != f"{HOST}:{port}" or not permits(request.method, request.path):
                abort(403)
            if request.path not in STATIC | {MARKER}:
                with mysql.connection.cursor() as cur:
                    cur.execute("START TRANSACTION READ ONLY")

        # Run before the application's own DB-backed session validation.
        handlers = app.before_request_funcs[None]
        handlers.insert(0, handlers.pop())
        print(f"Authenticated QA server: http://{HOST}:{port}", flush=True)
        print("Three temporary QA identities; all page requests read-only; all POST blocked.", flush=True)
        waitress_serve(app, host=HOST, port=port, threads=4, max_request_body_size=64 * 1024,
                       max_request_header_size=32768, connection_limit=100, channel_timeout=120,
                       expose_tracebacks=False, clear_untrusted_proxy_headers=True,
                       ident="AbilityHire-Auth-A11y-QA")
    finally:
        try:
            bundle.unlink(missing_ok=True)
            if committed:
                conn.begin()
                with conn.cursor() as cur:
                    for role in ("seeker", "publisher"):
                        cur.execute("DELETE FROM account_sessions WHERE token_digest=%s AND role=%s AND user_id=1",
                                    (digest(tokens[role]), role))
                    cur.execute("DELETE FROM admin_users WHERE admin_id=%s AND username=%s AND session_digest=%s",
                                (admin_id, admin_name, digest(tokens["admin"])))
                conn.commit()
                print("PASS | Temporary QA sessions removed", flush=True)
            else:
                conn.rollback()
        finally:
            conn.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose unprivileged local port")
    try:
        serve(args.port)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print("FAIL | " + type(exc).__name__ + " (check authenticated QA prerequisites)")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
