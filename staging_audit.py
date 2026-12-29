"""Local-only HTTPS rehearsal. No DNS/hosts changes, no certificate bypass."""
import argparse
from http.client import HTTPConnection, HTTPSConnection
from http.cookies import SimpleCookie
from html.parser import HTMLParser
import json
import re
import socket
import ssl
from pathlib import Path
from urllib.parse import urlencode

from staging_qa import HOST, DOMAIN, ORIGIN, BACKEND_PORT, MARKER_PATH


class LoopbackTLS(HTTPSConnection):
    """Use correct SNI and verification name, but connect only to loopback."""
    def __init__(self, context):
        super().__init__(DOMAIN, 443, timeout=10, context=context)

    def connect(self):
        sock = socket.create_connection((HOST, 443), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(sock, server_hostname=DOMAIN)
        except BaseException:
            sock.close()
            raise


def request(context, route, method="GET", data=None, headers=None, backend=False, http=False):
    if backend or http:
        conn = HTTPConnection(HOST, BACKEND_PORT if backend else 80, timeout=10)
    else:
        conn = LoopbackTLS(context)
    try:
        sent = {"Host": DOMAIN, "Connection": "close"}
        sent.update(headers or {})
        if data is not None:
            sent["Content-Type"] = "application/x-www-form-urlencoded"
            data = urlencode(data).encode()
        conn.request(method, route, body=data, headers=sent)
        response = conn.getresponse()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, response.read(1024*1024)
    finally:
        conn.close()


class TokenParser(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.tokens = []
        self.feed(body.decode("utf-8"))

    def handle_starttag(self, tag, attrs):
        if tag == "input":
            values = dict(attrs)
            if values.get("name") == "form_csrf" and values.get("value"):
                self.tokens.append(values["value"])


def secure_session(headers):
    cookie = SimpleCookie()
    cookie.load(headers.get("set-cookie", ""))
    session = cookie.get("session")
    if not session or not session["secure"] or not session["httponly"] or session["samesite"].lower() != "lax":
        raise ValueError("Expected secure staging session cookie")
    return "session=" + session.value


def run(ca):
    context = ssl.create_default_context(cafile=str(ca))
    results = []
    def check(ok, label):
        results.append(bool(ok))
        print(("PASS" if ok else "FAIL")+" | "+label)
    status, headers, body = request(context, MARKER_PATH)
    marker = json.loads(body)
    identity = status == 200 and marker == {"status":"qa-staging-v1","schema":"abilityhireqa",
        "proxy_ok":True,"release":True,"vector_enabled":False}
    check(identity, "Verified TLS certificate, canonical proxy and release-only QA backend")
    if not identity:
        return False
    status, headers, _ = request(context, "/health/live", http=True)
    check(status==308 and headers.get("location")==ORIGIN+"/health/live",
          "HTTP redirects to canonical HTTPS")
    status, _, _ = request(context, "/health/live", backend=True)
    check(status==400, "Direct backend HTTP without trusted proxy headers rejected")
    status, _, _ = request(context, "/health/live", headers={"Host":"incorrect.test"})
    check(status in (400,403,404,421), "Mismatched HTTPS Host rejected")
    status, _, body = request(context, MARKER_PATH, headers={
        "X-Forwarded-Proto":"http","X-Forwarded-For":"192.0.2.9",
        "X-Forwarded-Host":"incorrect.test","Forwarded":"proto=http;host=incorrect.test"})
    check(status==200 and json.loads(body).get("proxy_ok") is True,
          "Spoofed forwarded headers sanitized at proxy")
    status, headers, body = request(context, "/health/live")
    check(status==200 and json.loads(body)=={"status":"ok"}, "HTTPS liveness")
    status, _, body = request(context, "/health/ready")
    check(status==200 and json.loads(body)=={"status":"ready"}, "HTTPS database readiness")
    status, headers, body = request(context, "/job-matching?lang=en")
    check(status==200 and b'name="method"' in body and b'option value="vector"' not in body,
          "Release matching selector and public page")
    check(bool(headers.get("strict-transport-security")) and
          "frame-ancestors 'none'" in headers.get("content-security-policy","") and
          headers.get("cache-control")=="no-store" and
          bool(re.fullmatch(r"[a-f0-9]{32}",headers.get("x-request-id",""))),
          "HTTPS security headers and request correlation")
    try:
        cookie = secure_session(headers)
        tokens = TokenParser(body).tokens
        token = tokens[0] if tokens and len(set(tokens))==1 else None
    except (ValueError, UnicodeError):
        cookie, token = None, None
    check(bool(cookie and token), "Secure, HttpOnly, SameSite session and form token")
    if not cookie or not token:
        return False
    fields = {"mode":"demo","method":"lexical","skills":"Python, SQL"}
    status, _, _ = request(context, "/job-matching", "POST", {**fields,"form_csrf":token},
                           {"Cookie":cookie,"Origin":"https://incorrect.test","Sec-Fetch-Site":"cross-site"})
    check(status==403, "Cross-site POST rejected despite valid form token")
    same = {"Cookie":cookie,"Origin":ORIGIN,"Sec-Fetch-Site":"same-origin"}
    status, _, _ = request(context, "/job-matching", "POST", fields, same)
    check(status==403, "Same-origin POST without token rejected")
    status, _, body = request(context, "/job-matching", "POST", {**fields,"form_csrf":token}, same)
    check(status==200 and b"Fictional examples" in body and b"Keyword matching" in body,
          "HTTPS synthetic matching with valid form token")
    status, _, _ = request(context, "/job-matching/cv", "POST", {"form_csrf":token}, same)
    check(status==503, "Production PDF upload remains held")
    print(f"Summary: {sum(results)} PASS, {len(results)-sum(results)} FAIL")
    print("Local QA only; no production DNS, public certificate, real accounts or release approval.")
    return all(results)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ca",required=True,type=Path,help="local Caddy public root certificate only")
    args=parser.parse_args()
    try:
        return 0 if run(args.ca) else 1
    except Exception as exc:
        print("FAIL | "+type(exc).__name__+" (verify the staging backend, Caddy, and local root certificate)")
        return 1


if __name__=="__main__":
    raise SystemExit(main())
