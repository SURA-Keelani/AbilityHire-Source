"""Isolated loopback production-mode rehearsal behind a disposable TLS proxy."""
import getpass
import os
import secrets

from accessibility_qa import PAGES, STATIC
from database_integration import SOURCE, QA_USER

HOST = "127.0.0.1"
DOMAIN = "abilityhire.test"
ORIGIN = "https://" + DOMAIN
BACKEND_PORT = 5009
MARKER_PATH = "/__qa_staging"
ALLOWED = PAGES | STATIC | {"/health/live", "/health/ready", MARKER_PATH}
DB_READS = frozenset(("/jobs", "/accessibility_map", "/health/ready"))


def permits(method, path, mode=None, matching_method=None):
    if method == "GET":
        return path in ALLOWED
    return (method == "POST" and path == "/job-matching"
            and mode == "demo" and matching_method == "lexical")


def isolated_environment(password):
    # These values affect only this process. .env is never edited, and
    # explicitly empty external-service credentials override local values.
    return {"ABILITYHIRE_ENV": "production", "ABILITYHIRE_PROFILE": "release",
            "PUBLIC_BASE_URL": ORIGIN, "SECRET_KEY": secrets.token_hex(32),
            "MYSQL_HOST": HOST, "MYSQL_PORT": "3306", "MYSQL_DB": SOURCE,
            "MYSQL_USER": QA_USER, "MYSQL_PASSWORD": password,
            "GOOGLE_MAPS_API_KEY": "", "GMAIL_USERNAME": "", "GMAIL_PASSWORD": "",
            "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1",
            "PYTHON_DOTENV_DISABLED": "1"}


def serve():
    from database_integration import connect, check_tables, check_connection
    from authenticated_accessibility_qa import fixture_check
    from flask import abort, jsonify, request
    from waitress import serve as waitress_serve
    from deployment_config import deployment_settings, validate_release_dependencies
    from observability_core import configure_events
    from website import create_app, mysql
    from website.health import database_ready

    password = getpass.getpass("Dedicated QA MySQL password (not root): ")
    os.environ.update(isolated_environment(password))
    validate_release_dependencies(deployment_settings(os.environ, require_credentials=True))
    conn = connect(password, SOURCE, 3306)
    try:
        with conn.cursor() as cur:
            check_tables(cur, SOURCE)
            fixture_check(cur)
    finally:
        conn.close()
    configure_events()
    app = create_app()
    if app.testing or app.config["MYSQL_DB"] != SOURCE or app.config["MYSQL_USER"] != QA_USER:
        raise RuntimeError("Wrong staging configuration")
    with app.app_context():
        with mysql.connection.cursor() as cur:
            check_connection(cur, SOURCE)
        if not database_ready():
            raise RuntimeError("QA database not ready")

    @app.get(MARKER_PATH)
    def marker():
        return jsonify(status="qa-staging-v1", schema=SOURCE,
                       proxy_ok=request.is_secure and request.host == DOMAIN
                       and request.remote_addr == HOST,
                       release=app.config["ABILITYHIRE_PROFILE"] == "release",
                       vector_enabled=app.config["VECTOR_MATCHING_ENABLED"])

    @app.before_request
    def guard():
        matching = request.method == "POST" and request.path == "/job-matching"
        if not permits(request.method, request.path,
                       request.form.get("mode") if matching else None,
                       request.form.get("method") if matching else None):
            abort(403)
        if request.path in DB_READS:
            with mysql.connection.cursor() as cur:
                cur.execute("START TRANSACTION READ ONLY")

    print("PASS | Synthetic QA database and production configuration verified", flush=True)
    print(f"Staging backend: http://{HOST}:{BACKEND_PORT} (trusted local proxy only)", flush=True)
    print("No login, account writes, email, real CVs or public listener.", flush=True)
    waitress_serve(app, host=HOST, port=BACKEND_PORT, threads=4,
                   max_request_body_size=5*1024*1024, max_request_header_size=32768,
                   connection_limit=100, channel_timeout=120, expose_tracebacks=False,
                   clear_untrusted_proxy_headers=True, ident="AbilityHire-Staging-QA",
                   trusted_proxy=HOST, trusted_proxy_count=1,
                   trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"})


def main():
    try:
        serve()
        return 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:
        print("FAIL | " + type(exc).__name__ + " (check staging prerequisites)")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
