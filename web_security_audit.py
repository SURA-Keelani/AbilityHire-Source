"""Non-destructive anonymous checks against AbilityHire's local release rehearsal.

Connects only to 127.0.0.1, never follows redirects or persists cookies.
A guest-only cookie is reused in memory for form-token validation.
No account credentials, application IDs, uploads or real user data are submitted.
"""
import argparse
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
from http.cookies import SimpleCookie, CookieError
import json
import re
from urllib.parse import urlsplit, urlencode

HOST = "127.0.0.1"
MAX_BODY = 1024 * 1024


@dataclass
class Response:
    status: int
    headers: dict
    cookies: tuple
    body: bytes


def request_local(port, path, method="GET", headers=None, body=None):
    conn = HTTPConnection(HOST, port, timeout=10)
    try:
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        body = response.read(MAX_BODY + 1)
        if len(body) > MAX_BODY:
            raise ValueError("Local response exceeded audit size limit")
        return Response(response.status, {k.lower(): v for k, v in response.getheaders()},
                        tuple(v for k, v in response.getheaders() if k.lower() == "set-cookie"), body)
    finally:
        conn.close()


def json_matches(response, expected):
    try:
        return response.status == 200 and json.loads(response.body) == expected
    except (ValueError, UnicodeError):
        return False


def redirects_to(response, target, port):
    if response.status not in (302, 303):
        return False
    try:
        location = urlsplit(response.headers.get("location", ""))
        if location.netloc and (location.scheme != "http" or location.netloc != f"{HOST}:{port}"):
            return False
        if location.scheme and not location.netloc:
            return False
        return location.path == target and not location.query and not location.fragment
    except ValueError:
        return False


def cookie_flags(response):
    """Never print or retain any cookie contents."""
    for value in response.cookies:
        try:
            parsed = SimpleCookie(value)
            session = parsed.get("session")
            if session and session["httponly"] and session["samesite"].lower() in ("lax", "strict"):
                return True
        except CookieError:
            continue
    return False


def guest_form_credentials(response):
    """Extract a temporary anonymous session cookie and hidden token in memory."""
    match = re.search(rb'name="form_csrf" value="([A-Za-z0-9_-]{43})"', response.body)
    if not match:
        return None
    for value in response.cookies:
        try:
            morsel = SimpleCookie(value).get("session")
            if morsel:
                return "session=" + morsel.coded_value, match[1].decode("ascii")
        except CookieError:
            continue
    return None


def nonce_csp_matches(response):
    """Require the nonce in the header to match the approved external script."""
    policy = response.headers.get("content-security-policy", "")
    directives = {}
    for fragment in policy.split(";"):
        tokens = fragment.split()
        if tokens:
            directives[tokens[0]] = set(tokens[1:])
    scripts = directives.get("script-src", set())
    nonces = [re.fullmatch(r"'nonce-([A-Za-z0-9_-]{32})'", token) for token in scripts]
    values = [match[1] for match in nonces if match]
    if len(values) != 1 or scripts != {"'nonce-" + values[0] + "'", "'self'", "'strict-dynamic'"}:
        return False
    if directives.get("style-src") != {"'self'"} or any(
        directives.get(name) != {"'none'"} for name in ("script-src-attr", "style-src-attr", "object-src", "base-uri")
    ):
        return False
    marker = ('<script nonce="' + values[0] + '" src="/static/js/abilityhire.js" defer>').encode("ascii")
    return marker in response.body


def run_checks(port, fetch=request_local):
    results = []

    def require(label, passed):
        results.append(("PASS" if passed else "FAIL", label))

    def get(path):
        return fetch(port, path)

    def post(path, headers=None, data=None):
        fields = dict(headers or {})
        if data is not None:
            fields["Content-Type"] = "application/x-www-form-urlencoded"
            return fetch(port, path, "POST", fields, urlencode(data))
        return fetch(port, path, "POST", fields)

    live = get("/health/live")
    require("AbilityHire liveness", json_matches(live, {"status": "ok"}))
    # Avoid submitting requests to an unidentified service.
    if results[-1][0] == "FAIL":
        return results
    ready = get("/health/ready")
    require("Database readiness", json_matches(ready, {"status": "ready"}))
    matching = get("/job-matching")
    require("Release selector shows semantic AI and omits held vector method",
            matching.status == 200 and b'value="semantic"' in matching.body
            and b'value="vector"' not in matching.body)

    login = get("/login")
    require("Login page loads", login.status == 200)
    guest_credentials = guest_form_credentials(login)
    require("Login form has session-bound token", guest_credentials is not None)
    require("Nonce-based CSP and no inline scripts/styles", nonce_csp_matches(login))
    headers = login.headers
    require("Sensitive pages not cached", "no-store" in headers.get("cache-control", "").lower())
    require("Clickjacking headers", headers.get("x-frame-options", "").lower() == "deny"
            and "frame-ancestors 'none'" in headers.get("content-security-policy", ""))
    require("MIME-sniffing protection", headers.get("x-content-type-options", "").lower() == "nosniff")
    require("Referrer and permission policies", bool(headers.get("referrer-policy"))
            and bool(headers.get("permissions-policy")))
    admin_login = get("/admin/login")
    require("Anonymous admin session cookie HttpOnly and SameSite", admin_login.status == 200
            and cookie_flags(admin_login))

    for path, target, label in (
        ("/seekerdashboard", "/login", "Guest cannot open seeker dashboard"),
        ("/publisherdashboard", "/login", "Guest cannot open employer dashboard"),
        ("/my-applications", "/login", "Guest cannot open application history"),
        ("/applicants", "/login", "Guest cannot open employer applications"),
        ("/admin/", "/admin/login", "Guest cannot open admin dashboard"),
    ):
        require(label, redirects_to(get(path), target, port))

    # Only the temporary anonymous cookie is used; no real account or job ID.
    origin = f"http://{HOST}:{port}"
    require("Cross-site POST rejected", post("/logout", {
        "Origin": "https://untrusted.example", "Sec-Fetch-Site": "cross-site"}).status == 403)
    require("POST without origin/referrer/metadata rejected", post("/logout").status == 403)
    require("GET logout rejected", get("/logout").status == 405)
    guest_headers = {"Origin": origin, "Sec-Fetch-Site": "same-origin"}
    require("Same-origin POST without form token rejected", post("/logout", guest_headers).status == 403)
    if guest_credentials:
        cookie, token = guest_credentials
        guest_headers["Cookie"] = cookie
        require("Incorrect form token rejected",
                post("/apply_job", guest_headers, {"form_csrf": "invalid"}).status == 403)
        require("Anonymous application with valid form token rejected",
                redirects_to(post("/apply_job", guest_headers, {"form_csrf": token}), "/login", port))
    else:
        require("Incorrect form token rejected", False)
        require("Anonymous application with valid form token rejected", False)

    results.append(("REVIEW", "HTTPS, Secure cookies and HSTS require the actual TLS proxy"))
    results.append(("REVIEW", "Authenticated role boundaries and upload testing remain"))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5001)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    try:
        results = run_checks(args.port)
    except (OSError, HTTPException, ValueError):
        print("FAIL | Could not complete local HTTP checks. Start the release server and confirm its port.")
        return 1
    for status, label in results:
        print(f"{status:6} | {label}")
    counts = {status: sum(result[0] == status for result in results)
              for status in ("PASS", "REVIEW", "FAIL")}
    print(f"Summary: {counts['PASS']} PASS, {counts['REVIEW']} REVIEW, {counts['FAIL']} FAIL")
    print("Anonymous local checks only; no real account, data mutation or public security certification.")
    return 1 if counts["FAIL"] else (2 if counts["REVIEW"] else 0)


if __name__ == "__main__":
    raise SystemExit(main())
