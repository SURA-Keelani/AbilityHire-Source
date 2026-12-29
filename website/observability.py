"""Request correlation, safe errors and operational events for Flask."""
import secrets
import time

from flask import Flask, g, has_request_context, request, session
from werkzeug.exceptions import HTTPException
from observability_core import emit

JSON_ENDPOINTS = frozenset(("health_live", "health_ready", "views.api_cities",
                            "views.api_accessible_locations", "views.notifications_count"))
MESSAGES = {
    400: ("Invalid request", "طلب غير صالح", "Check the request and try again.", "تحقق من الطلب وحاول مجدداً."),
    403: ("Access denied", "الوصول مرفوض", "You cannot perform this action. Refresh the page if the form expired.", "لا يمكنك تنفيذ هذا الإجراء. حدّث الصفحة إذا انتهت صلاحية النموذج."),
    404: ("Page not found", "الصفحة غير موجودة", "The requested page is unavailable.", "الصفحة المطلوبة غير متاحة."),
    405: ("Method not allowed", "طريقة الطلب غير مسموحة", "Use the supported page or form.", "استخدم الصفحة أو النموذج المتاح."),
    413: ("Request too large", "حجم الطلب كبير", "Reduce the request size and try again.", "قلّل حجم الطلب وحاول مجدداً."),
    429: ("Too many requests", "طلبات كثيرة", "Wait and try again later.", "انتظر وحاول مرة أخرى لاحقاً."),
    500: ("Something went wrong", "حدث خطأ", "Please try again later. Use the reference below if contacting support.", "حاول لاحقاً. استخدم الرقم المرجعي أدناه عند التواصل مع الدعم."),
    503: ("Service temporarily unavailable", "الخدمة غير متاحة مؤقتاً", "Please try again later.", "حاول مرة أخرى لاحقاً."),
}
GENERIC = ("Request failed", "تعذر تنفيذ الطلب", "Please try again.", "حاول مرة أخرى.")


def request_id():
    if not hasattr(g, "request_id"):
        g.request_id = secrets.token_hex(16)
    return g.request_id


def context_fields():
    if not has_request_context():
        return {}
    return {"request_id": request_id(), "endpoint": request.endpoint or "unmatched",
            "method": request.method}


def handled_failure():
    # Never pass the exception, its message, parameters, SQL, or identifiers.
    # Preserve visibility for failures caught by routes returning 200 or 302.
    emit("handled_failure", **context_fields())


class AbilityHireFlask(Flask):
    def log_exception(self, exc_info):
        # Flask otherwise logs exception strings, stack traces, and request paths.
        # This policy is deliberately safe even when an exception contains secrets.
        emit("unhandled_failure", **context_fields())


def install_observability(app):
    @app.before_request
    def begin():
        request_id()
        g.request_started = time.perf_counter()

    @app.after_request
    def finish(response):
        rid = request_id()
        response.headers["X-Request-ID"] = rid
        elapsed = (time.perf_counter() - g.request_started)*1000 if hasattr(g, "request_started") else None
        emit("request", **context_fields(), status=response.status_code, duration_ms=elapsed)
        return response

    @app.errorhandler(HTTPException)
    def safe_error(error):
        # Preserve HTTP status and protocol headers (e.g. Allow / Retry-After).
        response = error.get_response()
        code = response.status_code
        if code < 400:
            return response
        rid = request_id()
        if request.endpoint in JSON_ENDPOINTS or request.path in ("/health/live", "/health/ready"):
            response.set_data(app.json.dumps({"error": "request_failed", "request_id": rid}))
            response.content_type = "application/json"
        else:
            arabic = request.args.get("lang") == "ar" or (
                request.args.get("lang") not in ("ar", "en") and session.get("site_locale") == "ar")
            heading_en, heading_ar, message_en, message_ar = MESSAGES.get(code, GENERIC)
            # Render directly without application context processors: error pages
            # must remain available even during a database outage.
            html = app.jinja_env.get_template("error.html").render(
                code=code, arabic=arabic, heading=heading_ar if arabic else heading_en,
                message=message_ar if arabic else message_en, request_id=rid)
            response.set_data(html)
            response.content_type = "text/html; charset=utf-8"
        response.headers["Cache-Control"] = "no-store"
        return response
