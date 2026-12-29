import unittest
from web_security_audit import Response, cookie_flags, json_matches, redirects_to, run_checks, nonce_csp_matches


class LocalAuditTests(unittest.TestCase):
    def test_redirect_only_accepts_expected_path_and_origin(self):
        for location in ("/login", "http://127.0.0.1:5001/login"):
            self.assertTrue(redirects_to(Response(302, {"location": location}, (), b""), "/login", 5001))
        for location in ("https://evil.example/login", "//evil.example/login", "/login?next=evil"):
            self.assertFalse(redirects_to(Response(302, {"location": location}, (), b""), "/login", 5001))

    def test_cookie_flags(self):
        self.assertTrue(cookie_flags(Response(200, {}, ("session=example; HttpOnly; SameSite=Lax",), b"")))
        self.assertFalse(cookie_flags(Response(200, {}, ("session=example; SameSite=Lax",), b"")))

    def test_health_json_strict(self):
        self.assertTrue(json_matches(Response(200, {}, (), b'{"status":"ok"}'), {"status": "ok"}))
        self.assertFalse(json_matches(Response(503, {}, (), b'{"status":"ok"}'), {"status": "ok"}))

    def test_wrong_service_stops_before_any_post(self):
        calls = []
        def fetch(port, path, method="GET", headers=None, body=None):
            calls.append((path, method))
            return Response(200, {}, (), b"not AbilityHire")
        self.assertEqual(run_checks(5001, fetch), [("FAIL", "AbilityHire liveness")])
        self.assertEqual(calls, [("/health/live", "GET")])

    def test_expected_release_response_set(self):
        security = {
            "cache-control": "no-store", "x-frame-options": "DENY",
            "content-security-policy": "default-src 'self'; script-src 'nonce-" + "a"*32 + "' 'strict-dynamic' 'self'; script-src-attr 'none'; style-src 'self'; style-src-attr 'none'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            "x-content-type-options": "nosniff", "referrer-policy": "strict-origin-when-cross-origin",
            "permissions-policy": "geolocation=()",
        }
        def fetch(port, path, method="GET", headers=None, body=None):
            if path == "/health/live":
                return Response(200, {}, (), b'{"status":"ok"}')
            if path == "/health/ready":
                return Response(200, {}, (), b'{"status":"ready"}')
            if path == "/job-matching":
                return Response(200, {}, (), b'<option value="semantic">Semantic</option>')
            if path == "/login":
                return Response(200, security, ("session=synthetic; HttpOnly; SameSite=Lax",), b'<input name="form_csrf" value="' + b'a'*43 + b'"><script nonce="' + b'a'*32 + b'" src="/static/js/abilityhire.js" defer></script>')
            if path == "/admin/login":
                return Response(200, {}, ("session=synthetic; HttpOnly; SameSite=Lax",), b"")
            if path == "/admin/":
                return Response(302, {"location": "/admin/login"}, (), b"")
            if path == "/logout":
                return Response(403 if method == "POST" else 405, {}, (), b"")
            if path == "/apply_job" and body == "form_csrf=invalid":
                return Response(403, {}, (), b"")
            return Response(302, {"location": "/login"}, (), b"")
        results = run_checks(5001, fetch)
        self.assertEqual(sum(status == "PASS" for status, _ in results), 22)
        self.assertEqual(sum(status == "REVIEW" for status, _ in results), 2)
        self.assertFalse(any(status == "FAIL" for status, _ in results))

    def test_nonce_mismatch_fails(self):
        policy = ("script-src 'nonce-" + "a"*32 + "' 'strict-dynamic' 'self'; "
                  "style-src 'self'; script-src-attr 'none'; style-src-attr 'none'; "
                  "object-src 'none'; base-uri 'none'")
        wrong = Response(200, {"content-security-policy": policy}, (),
                         b'<script nonce="' + b'b'*32 + b'" src="/static/js/abilityhire.js" defer>')
        self.assertFalse(nonce_csp_matches(wrong))
