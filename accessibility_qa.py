"""Loopback accessibility rehearsal with synthetic QA DB; no account writes."""
import argparse
import getpass
import os
import secrets

HOST = "127.0.0.1"
PORT = 5006
MARKER_PATH = "/__qa_accessibility"
MARKER = {"status": "qa-accessibility-v1", "schema": "abilityhireqa"}
PAGES = frozenset(("/", "/jobs", "/job-matching", "/accessibility_map", "/employers",
                   "/about", "/login", "/signup", "/forget_password", "/admin/login"))
STATIC = frozenset(("/static/css/abilityhire.css", "/static/js/abilityhire.js"))


def permits(method, path, mode=None, matching_method=None):
    if method == "GET":
        return path in PAGES | STATIC | {MARKER_PATH}
    # Only a fictional read-only matching request, never CVs, account creation,
    # login/SMTP, or any other mutation.
    return method == "POST" and path == "/job-matching" and mode == "demo" and matching_method == "lexical"


def serve(port):
    from database_integration import SOURCE, QA_USER, connect, check_connection, check_tables
    from flask import abort, request, jsonify
    from waitress import serve as waitress_serve
    from website import create_app, mysql

    os.environ.update(ABILITYHIRE_ENV="local", ABILITYHIRE_PROFILE="release",
                      HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    password = getpass.getpass("Dedicated QA MySQL password (not root): ")
    conn = connect(password, SOURCE, 3306)
    try:
        with conn.cursor() as cur:
            check_tables(cur, SOURCE)
            cur.execute("SELECT jobtitle FROM job ORDER BY JobID")
            if tuple(cur.fetchall()) != (("QA Job 1",), ("QA Job 2",)):
                raise RuntimeError("Expected only the two QA job fixtures")
    finally:
        conn.close()

    app = create_app({"MYSQL_HOST": HOST, "MYSQL_PORT": 3306, "MYSQL_DB": SOURCE,
                      "MYSQL_USER": QA_USER, "MYSQL_PASSWORD": password,
                      "SECRET_KEY": secrets.token_hex(32), "SESSION_COOKIE_SECURE": False,
                      "PUBLIC_BASE_URL": "", "VECTOR_MATCHING_ENABLED": False})
    with app.app_context():
        with mysql.connection.cursor() as cur:
            check_connection(cur, SOURCE)

    @app.get(MARKER_PATH)
    def marker():
        return jsonify(MARKER)

    @app.before_request
    def guard():
        matching = request.method == "POST" and request.path == "/job-matching"
        if not permits(request.method, request.path,
                       request.form.get("mode") if matching else None,
                       request.form.get("method") if matching else None):
            abort(403)
        if request.path in ("/jobs", "/accessibility_map"):
            with mysql.connection.cursor() as cur:
                cur.execute("SET SESSION TRANSACTION READ ONLY")

    print("QA Accessibility server: http://127.0.0.1:" + str(port), flush=True)
    print("Synthetic listings only. Account, upload and external-map actions are not tested.", flush=True)
    waitress_serve(app, host=HOST, port=port, threads=4,
                   max_request_body_size=5 * 1024 * 1024,
                   max_request_header_size=32768, connection_limit=100,
                   channel_timeout=120, expose_tracebacks=False,
                   clear_untrusted_proxy_headers=True, ident="AbilityHire-A11y-QA")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose local unprivileged port")
    try:
        serve(args.port)
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print("FAIL | " + type(exc).__name__ + " (check QA server prerequisites)")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
