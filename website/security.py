"""Local prototype security boundary. No client-supplied role/identity is trusted."""
import hashlib
import hmac
import secrets
import threading
import time
from collections import OrderedDict
from urllib.parse import urlsplit

def valid_token(value):
    return isinstance(value,str) and len(value)==43 and value.isascii() and all(c.isalnum() or c in "-_" for c in value)

def digest(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

def origin(value):
    if not value or any(ord(c)<32 or c=="\\" for c in value):
        return None
    try:
        parsed=urlsplit(value)
        if parsed.scheme not in ("http","https") or not parsed.hostname or parsed.username or parsed.password:
            return None
        return (parsed.scheme,parsed.hostname,parsed.port or (443 if parsed.scheme=="https" else 80))
    except ValueError:
        return None

def same_origin_request(host, supplied_origin, referrer, fetch_site):
    # Fetch Metadata is browser-controlled. Do not treat sibling subdomains as trusted.
    if fetch_site and fetch_site!="same-origin":
        return False
    expected=origin(host)
    if not expected:
        return False
    if supplied_origin and supplied_origin!="null":
        return origin(supplied_origin)==expected
    if supplied_origin=="null":
        return fetch_site=="same-origin"
    if referrer:
        return origin(referrer)==expected
    return fetch_site=="same-origin"

def safe_return(candidate, host, fallback):
    if not candidate or any(ord(c)<32 or c=="\\" for c in candidate) or candidate.startswith("//"):
        return fallback
    try:
        target=urlsplit(candidate)
        if target.netloc or target.scheme:
            if not origin(candidate) or origin(candidate)!=origin(host): return fallback
        if not target.path.startswith("/") or target.path.startswith("//"):
            return fallback
        return target.path+("?" + target.query if target.query else "")
    except ValueError:
        return fallback

class LocalRateLimiter:
    """Bounded process-local fixed window. Deploy shared limits before multi-worker use."""
    def __init__(self,max_buckets=4096,window=900):
        self.buckets=OrderedDict()
        self.max_buckets=max_buckets
        self.window=window
        self.lock=threading.Lock()
    def allow(self,key,limit,now=None):
        now=time.monotonic() if now is None else now
        with self.lock:
            start,count=self.buckets.get(key,(now,0))
            if now-start>=self.window: start,count=now,0
            count+=1
            self.buckets[key]=(start,count)
            self.buckets.move_to_end(key)
            while len(self.buckets)>self.max_buckets: self.buckets.popitem(last=False)
            return count<=limit

def new_account_session(cursor,role,user_id):
    token=secrets.token_urlsafe(32)
    cursor.execute("DELETE FROM account_sessions WHERE expires_at<=UTC_TIMESTAMP()")
    cursor.execute("INSERT INTO account_sessions (token_digest,role,user_id,expires_at) VALUES (%s,%s,%s,DATE_ADD(UTC_TIMESTAMP(),INTERVAL 60 MINUTE))",(digest(token),role,user_id))
    return token

def clear_session():
    from flask import session
    locale=session.get("site_locale","en")
    session.clear()
    session["site_locale"]=locale

def activate_session(role,user_id,token):
    from flask import session
    clear_session()
    session.update(role=role,user_id=user_id,account_session=token)
    session.permanent=True

def revoke_current(cursor):
    from flask import session
    token=session.get("account_session")
    if valid_token(token):
        cursor.execute("DELETE FROM account_sessions WHERE token_digest=%s",(digest(token),))

def form_csrf_token():
    """Random, session-bound form token; regenerated on session rotation."""
    from flask import session
    token = session.get("_form_csrf")
    if not valid_token(token):
        token = secrets.token_urlsafe(32)
        session["_form_csrf"] = token
    return token


def form_csrf_matches(expected, supplied):
    return valid_token(expected) and valid_token(supplied) and hmac.compare_digest(expected, supplied)


def csp_nonce():
    """Unique per-response script authorization; never reused across requests."""
    from flask import g
    nonce = getattr(g, "_csp_nonce", None)
    if nonce is None:
        nonce = secrets.token_urlsafe(24)
        g._csp_nonce = nonce
    return nonce


def install_security(app):
    from .observability import handled_failure
    from flask import abort,request,session,redirect,url_for
    from . import mysql
    app.context_processor(lambda: {"form_csrf_token": form_csrf_token, "csp_nonce": csp_nonce})
    limiter=LocalRateLimiter()
    limits={"auth.login":25,"auth.signup":15,"auth.forget_password":6,"auth.reset_password_token":15,"admin.login":20,"views.job_matching":50,"views.cv_skill_suggestions":15}
    @app.before_request
    def security_boundary():
        if request.endpoint=="static": return
        # The local resource-limited process is not a full privilege/network
        # sandbox. Hold public uploads until a separately isolated service exists.
        if (request.endpoint == "views.cv_skill_suggestions"
                and app.config["ABILITYHIRE_ENV"] == "production"):
            abort(503)
        # Historic isolated route tests use synthetic identities without a real DB.
        # Dedicated security tests explicitly exercise the enabled middleware.
        if app.testing and not app.config.get("SECURITY_TESTING",False): return
        if request.method not in ("GET","HEAD","OPTIONS"):
            if not same_origin_request(request.host_url,request.headers.get("Origin"),request.referrer,request.headers.get("Sec-Fetch-Site")):
                abort(403)
            if request.endpoint in limits:
                key=str(app.secret_key).encode()
                bucket=hmac.new(key,(request.endpoint+":"+(request.remote_addr or "unknown")).encode(),hashlib.sha256).hexdigest()
                if not limiter.allow(bucket,limits[request.endpoint]): abort(429)
            # Bound CV request size before parsing its multipart form for the token.
            if request.endpoint == "views.cv_skill_suggestions":
                from .cv_skills import MAX_CV_BYTES
                limit = MAX_CV_BYTES + 65536
                request.max_content_length = min(request.max_content_length or limit, limit)
                if request.content_length is not None and request.content_length > request.max_content_length:
                    abort(413)
            supplied = request.form.getlist("form_csrf")
            if len(supplied) != 1 or not form_csrf_matches(session.get("_form_csrf"), supplied[0]):
                abort(403, description="Invalid or expired form. Refresh the page and try again.")
        # Discard stale pre-upgrade signup data (including any hash in the old cookie).
        if isinstance(session.get("basic_info"),dict) and "password" in session["basic_info"]:
            session.pop("basic_info",None)
        if session.get("role") in ("seeker","publisher") and session.get("user_id"):
            token=session.get("account_session")
            if not valid_token(token):
                clear_session()
                return redirect(url_for("auth.login"))
            cur=None
            try:
                cur=mysql.connection.cursor()
                cur.execute("SELECT 1 FROM account_sessions WHERE token_digest=%s AND role=%s AND user_id=%s AND expires_at>UTC_TIMESTAMP()",(digest(token),session["role"],session["user_id"]))
                active=cur.fetchone()
            except Exception:
                handled_failure()
                abort(503)
            finally:
                if cur is not None: cur.close()
            if not active:
                clear_session()
                return redirect(url_for("auth.login"))
    @app.after_request
    def security_headers(response):
        response.headers["X-Content-Type-Options"]="nosniff"
        response.headers["X-Frame-Options"]="DENY"
        response.headers["Referrer-Policy"]="strict-origin-when-cross-origin"
        if request.endpoint=="auth.reset_password_token": response.headers["Referrer-Policy"]="no-referrer"
        response.headers["Permissions-Policy"]="geolocation=(), camera=(), microphone=(self)"
        # Nonce-authorized script, strict-dynamic for supporting browsers, self fallback
        # for older browsers; block inline handlers and inline styling.
        response.headers["Content-Security-Policy"]=(
            f"default-src 'self'; script-src 'nonce-{csp_nonce()}' 'strict-dynamic' 'self'; "
            "script-src-attr 'none'; style-src 'self'; style-src-attr 'none'; "
            "img-src 'self' data:; font-src 'self'; frame-src https://www.openstreetmap.org; "
            "frame-ancestors 'none'; base-uri 'none'; object-src 'none'; form-action 'self'"
        )
        if app.config.get("SESSION_COOKIE_SECURE") and request.is_secure:
            response.headers["Strict-Transport-Security"]="max-age=31536000"
        if request.endpoint!="static": response.headers["Cache-Control"]="no-store"
        return response
