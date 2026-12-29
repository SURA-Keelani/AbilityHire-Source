import os
import secrets
from io import BytesIO

from dotenv import load_dotenv
from flask import Request, abort, request, session
from .observability import AbilityHireFlask, install_observability
from deployment_config import deployment_settings, validate_release_dependencies
from flask_babel import Babel
from flask_mysqldb import MySQL

mysql = MySQL()


class AbilityHireRequest(Request):
    """Keep CV multipart streams in memory instead of temporary upload files."""

    def _get_file_stream(self, total_content_length, content_type, filename=None,
                         content_length=None):
        if self.path == "/job-matching/cv":
            return BytesIO()
        return super()._get_file_stream(total_content_length, content_type, filename, content_length)


def create_app(test_config=None):
    load_dotenv()
    app = AbilityHireFlask(__name__)
    app.request_class = AbilityHireRequest
    # Local-only fallback invalidates sessions after restart; set SECRET_KEY for stable sessions.
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
        MYSQL_HOST=os.getenv("MYSQL_HOST", "127.0.0.1"),
        MYSQL_PORT=int(os.getenv("MYSQL_PORT", "3306")),
        MYSQL_USER=os.getenv("MYSQL_USER", "abilityhire"),
        MYSQL_PASSWORD=os.getenv("MYSQL_PASSWORD", ""),
        MYSQL_DB=os.getenv("MYSQL_DB", "abilityhire"),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true",
        PERMANENT_SESSION_LIFETIME=3600,
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,
        BABEL_DEFAULT_LOCALE="en",
        BABEL_SUPPORTED_LOCALES=["en", "ar"],
        GOOGLE_MAPS_API_KEY=os.getenv("GOOGLE_MAPS_API_KEY", ""),
        PUBLIC_BASE_URL=os.getenv("PUBLIC_BASE_URL", ""),
        SESSION_REFRESH_EACH_REQUEST=False,
    )
    app.config.update(deployment_settings(os.environ))
    if test_config:
        app.config.update(test_config)

    if not app.testing:
        validate_release_dependencies(app.config)

    install_observability(app)

    if app.config["ABILITYHIRE_ENV"] == "production":
        @app.before_request
        def enforce_production_origin():
            # Reject direct HTTP and noncanonical host/port, including spoofed hosts.
            if not request.is_secure or request.host_url.rstrip("/") != app.config["PUBLIC_BASE_URL"]:
                abort(400)

    @app.before_request
    def choose_site_locale():
        language = request.args.get("lang")
        if language in ("en", "ar"):
            session["site_locale"] = language

    def get_locale():
        lang = request.args.get("lang")
        supported = app.config["BABEL_SUPPORTED_LOCALES"]
        return lang if lang in supported else request.accept_languages.best_match(supported)

    Babel(app, locale_selector=get_locale)
    mysql.init_app(app)

    from .auth import auth
    from .views import views
    from .admin import admin, register_admin_cli

    app.register_blueprint(auth)
    app.register_blueprint(views)
    app.register_blueprint(admin)
    register_admin_cli(app)
    from .security import install_security
    install_security(app)
    from .health import install_health
    install_health(app)
    return app
