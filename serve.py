"""Loopback-only WSGI runner for local rehearsal or a trusted HTTPS proxy."""
import argparse
import os


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check configuration and database access only")
    parser.add_argument("--port", type=int, default=5000)
    parser.add_argument("--log-file", help="optional rotating JSON event log outside repository")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be 1–65535")

    from dotenv import load_dotenv
    from deployment_config import deployment_settings, validate_release_dependencies
    load_dotenv()
    try:
        settings = deployment_settings(os.environ, require_credentials=True)
        validate_release_dependencies(settings)
    except ValueError as error:
        parser.exit(1, f"Configuration check failed: {error}\n")

    from observability_core import configure_events, emit
    try:
        configure_events(args.log_file)
    except (ValueError, OSError):
        parser.exit(1, "Cannot initialize private operational log. Check path and permissions.\n")

    from website import create_app
    from website.health import database_ready
    try:
        app = create_app()
        with app.app_context():
            ready = database_ready()
    except Exception:
        ready = False
    if not ready:
        emit("startup_not_ready")
        parser.exit(1, "Database readiness: FAILED. Check private connection settings, schema and migrations 001–004.\n")
    emit("startup_ready")
    print("Configuration: OK\nDatabase readiness: OK", flush=True)
    if settings["ABILITYHIRE_PROFILE"] == "release":
        print("Release dependency gate: OK (ChromaDB disabled)", flush=True)
    if args.check:
        return

    # Release startup warms the installed local model before the listener starts.
    # Configuration-only checks and development workflows stay lightweight.
    if settings["ABILITYHIRE_PROFILE"] == "release":
        from website.semantic_matching import report_semantic_warmup
        report_semantic_warmup()

    from waitress import serve
    options = dict(host="127.0.0.1", port=args.port, threads=4,
                   max_request_body_size=5 * 1024 * 1024,
                   max_request_header_size=32768, connection_limit=100,
                   channel_timeout=120, expose_tracebacks=False,
                   clear_untrusted_proxy_headers=True, ident="AbilityHire")
    if settings["ABILITYHIRE_ENV"] == "production":
        # The only permitted upstream is a local reverse proxy that overwrites
        # both forwarded headers and preserves the canonical Host header.
        options.update(trusted_proxy="127.0.0.1", trusted_proxy_count=1,
                       trusted_proxy_headers={"x-forwarded-for", "x-forwarded-proto"})
        print("HTTPS proxy mode: do not expose this backend directly.", flush=True)
    else:
        print(f"Local WSGI rehearsal: http://127.0.0.1:{args.port}", flush=True)
    serve(app, **options)


if __name__ == "__main__":
    main()
