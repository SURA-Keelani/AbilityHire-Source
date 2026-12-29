"""Bounded loopback-only AbilityHire performance rehearsal using synthetic QA data.

Run "serve" in the clean release environment, then "run" in a second terminal.
The isolated server serves a fixed read-only workload and never uses the live DB.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import getpass
from http.client import HTTPConnection, HTTPException
import math
import os
import secrets
import time
from urllib.parse import urlencode

from web_security_audit import Response, guest_form_credentials, json_matches

HOST = "127.0.0.1"
PORT = 5004
MARKER_PATH = "/__qa_performance"
MARKER = {"status": "qa-performance-v2", "schema": "abilityhireqa", "threads": 4}
MAX_BODY = 1024 * 1024
PAGES = (
    ("Home", "/", b"AbilityHire"),
    ("Jobs (MySQL)", "/jobs", b"QA Job 1"),
    ("Accessibility map (MySQL)", "/accessibility_map", b"QA Job 1"),
    ("Database readiness", "/health/ready", b""),
)
GET_PATHS = frozenset(path for _, path, _ in PAGES) | {
    MARKER_PATH, "/health/live", "/job-matching"}


def request_local(port, path, method="GET", headers=None, body=None, timeout=15):
    if (method == "GET" and path not in GET_PATHS
            or method == "POST" and path != "/job-matching"
            or method not in ("GET", "POST")):
        raise ValueError("Request outside fixed benchmark workload")
    conn = HTTPConnection(HOST, port, timeout=timeout)
    try:
        fields = {"Accept-Language": "en", "Connection": "close"}
        fields.update(headers or {})
        conn.request(method, path, body=body, headers=fields)
        response = conn.getresponse()
        payload = response.read(MAX_BODY + 1)
        if len(payload) > MAX_BODY:
            raise ValueError("Response exceeds benchmark size limit")
        return Response(response.status, {k.lower(): v for k, v in response.getheaders()},
                        tuple(v for k, v in response.getheaders() if k.lower() == "set-cookie"),
                        payload)
    finally:
        conn.close()


@dataclass(frozen=True)
class Sample:
    label: str
    seconds: float
    outcome: str  # OK, FAIL, FALLBACK


def timed(label, action):
    start = time.perf_counter()
    try:
        outcome = action()
    except (OSError, HTTPException, ValueError):
        outcome = "FAIL"
    return Sample(label, time.perf_counter() - start, outcome)


def percentile(values, fraction):
    """Nearest-rank percentile; report small sample sizes alongside p95."""
    ordered = sorted(values)
    if not ordered:
        return None
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)]


def stats(samples, elapsed):
    ok = [s.seconds * 1000 for s in samples if s.outcome == "OK"]
    return {"count": len(samples), "ok": len(ok),
            "fail": sum(s.outcome == "FAIL" for s in samples),
            "fallback": sum(s.outcome == "FALLBACK" for s in samples),
            "p50": percentile(ok, .50), "p95": percentile(ok, .95),
            "max": max(ok) if ok else None,
            "rps": len(ok) / elapsed if elapsed > 0 else 0.0}


def page_sample(port, page, fetch=request_local):
    label, path, marker = page

    def action():
        result = fetch(port, path)
        if path == "/health/ready":
            return "OK" if json_matches(result, {"status": "ready"}) else "FAIL"
        return "OK" if result.status == 200 and marker in result.body else "FAIL"

    return timed(label, action)


def matching_outcome(response, method):
    if response.status != 200:
        return "FAIL"
    body = response.body
    if b'Machine Learning Engineer' not in body or b'6 jobs compared' not in body:
        return "FAIL"
    if method == "semantic" and b"Semantic model unavailable. Showing keyword matching instead." in body:
        return "FALLBACK"
    engine = "Semantic AI" if method == "semantic" else "Keyword matching"
    return "OK" if ("jobs compared · " + engine).encode("utf-8") in body else "FAIL"


def matching_sample(port, method, fetch=request_local):
    # Each synthetic client gets an anonymous form token; this setup is excluded
    # from POST latency but included in batch wall time / throughput.
    try:
        form = fetch(port, "/job-matching")
        credentials = guest_form_credentials(form) if form.status == 200 else None
    except (OSError, HTTPException, ValueError):
        credentials = None
    if not credentials:
        return Sample(method, 0.0, "FAIL")
    cookie, token = credentials
    headers = {"Origin": f"http://{HOST}:{port}", "Sec-Fetch-Site": "same-origin",
               "Cookie": cookie, "Content-Type": "application/x-www-form-urlencoded"}
    fields = urlencode({"form_csrf": token, "skills": "Python, SQL",
                        "mode": "demo", "method": method})

    def action():
        response = fetch(port, "/job-matching", "POST", headers, fields, timeout=90)
        return matching_outcome(response, method)

    return timed(method, action)


def batch(tasks, workers, invoke):
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = list(executor.map(invoke, tasks))
    return results, time.perf_counter() - start


def print_stats(label, results, elapsed, budget_ms=None):
    summary = stats(results, elapsed)
    if summary["p95"] is None:
        times = "p50=- p95=- max=-"
    else:
        times = (f"p50={summary['p50']:.0f}ms p95={summary['p95']:.0f}ms "
                 f"max={summary['max']:.0f}ms")
    print(f"{label:32} n={summary['count']:3} OK={summary['ok']:3} "
          f"FAIL={summary['fail']} fallback={summary['fallback']} | {times} "
          f"| {summary['rps']:.1f} successful/s", flush=True)
    if summary["fail"]:
        return "FAIL"
    if summary["fallback"] or (budget_ms is not None and summary["p95"] is not None
                               and summary["p95"] > budget_ms):
        return "REVIEW"
    return "PASS"


def preflight(port, fetch=request_local):
    if not json_matches(fetch(port, MARKER_PATH), MARKER):
        return False
    if not (json_matches(fetch(port, "/health/live"), {"status": "ok"})
            and json_matches(fetch(port, "/health/ready"), {"status": "ready"})):
        return False
    jobs = fetch(port, "/jobs")
    return jobs.status == 200 and b"QA Job 1" in jobs.body and b"QA Job 2" in jobs.body


def run(port, fetch=request_local):
    if not preflight(port, fetch):
        print("FAIL | Start the dedicated QA performance server; ordinary AbilityHire servers are not accepted.")
        return 1
    print("PASS | Isolated QA server and database preflight")
    outcomes = []
    print("\nHTTP GET stages (24 requests each, six per endpoint):", flush=True)
    for concurrency in (1, 4, 8):
        results, elapsed = batch(PAGES * 6, concurrency, lambda page: page_sample(port, page, fetch))
        status = print_stats(f"GET concurrency={concurrency}", results, elapsed, 1000)
        outcomes.append(status)
        # Per-route latency at this stage; throughput is the full blended stage.
        for label, _, _ in PAGES:
            subset = [sample for sample in results if sample.label == label]
            route = stats(subset, elapsed)
            delays = (f"p50={route['p50']:.0f}ms p95={route['p95']:.0f}ms"
                      if route["p95"] is not None else "p50=- p95=-")
            print(f"  {label:29} n={len(subset)} {delays} FAIL={route['fail']}")
        if status == "FAIL":
            print("FAIL | Stopped before additional load.")
            return 1

    print("\nMatching: fictional examples; form setup not timed in POST latency.", flush=True)
    for workers, requests in ((1, 4), (4, 8)):
        results, elapsed = batch(["lexical"] * requests, workers,
                                 lambda method: matching_sample(port, method, fetch))
        status = print_stats(f"Keyword concurrency={workers}", results, elapsed, 1500)
        outcomes.append(status)
        if status == "FAIL":
            print("FAIL | Stopped before semantic workload.")
            return 1

    print("\nSemantic first HTTP request (after startup warm-up attempt):", flush=True)
    cold_start = time.perf_counter()
    cold = matching_sample(port, "semantic", fetch)
    status = print_stats("Semantic first HTTP request", [cold], time.perf_counter() - cold_start, 8000)
    outcomes.append(status)
    if status == "FAIL":
        return 1
    if cold.outcome == "FALLBACK":
        print("REVIEW | Semantic model unavailable; keyword fallback is not a semantic latency result.")
    else:
        for workers, requests in ((1, 4), (2, 6)):
            results, elapsed = batch(["semantic"] * requests, workers,
                                     lambda method: matching_sample(port, method, fetch))
            status = print_stats(f"Semantic concurrency={workers}", results, elapsed, 8000)
            outcomes.append(status)
            if status == "FAIL":
                return 1
            if any(sample.outcome == "FALLBACK" for sample in results):
                break
    counts = {value: outcomes.count(value) for value in ("PASS", "REVIEW", "FAIL")}
    print(f"\nSummary: {counts['PASS']} PASS, {counts['REVIEW']} REVIEW, {counts['FAIL']} FAIL (measured stages)")
    print("Local small-data baseline only; budgets are provisional, not production SLAs.")
    return 2 if counts["REVIEW"] else 0


def serve(port):
    from database_integration import SOURCE, QA_USER, connect, check_connection, check_tables
    from werkzeug.exceptions import Forbidden
    from flask import request, jsonify
    from waitress import serve as waitress_serve
    from website import create_app, mysql

    # Local inference only, independent of existing .env database configuration.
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
    def qa_marker():
        return jsonify(MARKER)

    @app.before_request
    def workload_only():
        if request.method == "GET" and request.path in GET_PATHS:
            pass
        elif request.method == "POST" and request.path == "/job-matching":
            if request.form.get("mode") != "demo" or request.form.get("method") not in ("lexical", "semantic"):
                raise Forbidden()
        else:
            raise Forbidden()
        # DB-backed GET handlers use a read-only session, and only the selected
        # fictional-demo matching POST is accepted. No account or upload routes.
        if request.path in ("/jobs", "/accessibility_map", "/health/ready"):
            with mysql.connection.cursor() as cur:
                cur.execute("SET SESSION TRANSACTION READ ONLY")

    from website.semantic_matching import report_semantic_warmup
    report_semantic_warmup()
    print("QA Performance server: http://127.0.0.1:" + str(port), flush=True)
    print("Synthetic MySQL database only; offline AI; 4 Waitress threads.", flush=True)
    waitress_serve(app, host=HOST, port=port, threads=4,
                   max_request_body_size=5 * 1024 * 1024,
                   max_request_header_size=32768, connection_limit=100,
                   channel_timeout=120, expose_tracebacks=False,
                   clear_untrusted_proxy_headers=True, ident="AbilityHire-QA")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("serve", "run"))
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose an unprivileged local port (1024–65535)")
    try:
        if args.phase == "serve":
            serve(args.port)
            return 0
        return run(args.port)
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130
    except Exception as exc:
        print("FAIL | " + type(exc).__name__ + " (check local QA prerequisites and port)")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
