"""Minimal deployment probes; never return database exceptions or record data."""
import logging
from flask import jsonify

logger = logging.getLogger(__name__)

# Fixed identifiers from the clean schema and migrations 001–004.
TABLES = (
    "jobseeker", "jobpublisher", "job", "applyto", "favorites",
    "notifications", "user_settings", "password_resets", "job_accommodations",
    "application_status_events", "admin_users", "job_moderation", "job_reports",
    "admin_audit_events", "pending_registrations", "account_sessions",
)


def database_ready():
    from . import mysql
    cursor = None
    ready = False
    try:
        cursor = mysql.connection.cursor()
        for table in TABLES:
            cursor.execute(f"SELECT 1 FROM `{table}` LIMIT 0")
        ready = True
    except Exception:
        logger.warning("Database readiness probe failed")
    finally:
        if cursor is not None:
            try:
                cursor.close()
            except Exception:
                # Do not disclose exception text, identifiers or connection settings.
                logger.warning("Database readiness cursor cleanup failed")
                ready = False
    return ready


def install_health(app):
    @app.get("/health/live")
    def health_live():
        return jsonify(status="ok")

    @app.get("/health/ready")
    def health_ready():
        ready = database_ready()
        return jsonify(status="ready" if ready else "not_ready"), 200 if ready else 503
