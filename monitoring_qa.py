"""Loopback health/error/log correlation rehearsal; no account or database writes."""
import argparse
import json
import secrets
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler

from observability_core import ID


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


def probe(port, route, method="GET", data=None):
    origin = f"http://127.0.0.1:{port}"
    request = Request(origin+route, data=data, method=method, headers={
        "Origin": origin, "Sec-Fetch-Site": "same-origin"})
    opener = build_opener(ProxyHandler({}), NoRedirect())
    try:
        response = opener.open(request, timeout=10)
    except HTTPError as error:
        response = error
    with response:
        return response.status, {key.lower(): value for key, value in response.headers.items()}, response.read(65536)


def read_events(path):
    # Read rotated files oldest first; skip a partial last line if writer is active.
    files = [Path(str(path)+f".{index}") for index in (3, 2, 1)] + [path]
    for file in files:
        if file.is_file():
            with file.open(encoding="utf-8") as handle:
                for line in handle:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict) and row.get("event"):
                        yield row


def percentile95(values):
    import math
    return sorted(values)[max(0, math.ceil(.95*len(values))-1)] if values else None


def summarize(events):
    requests = [e for e in events if e.get("event")=="request" and isinstance(e.get("status"), int)]
    durations = [e["duration_ms"] for e in requests if isinstance(e.get("duration_ms"), (int,float))]
    return {"requests":len(requests), "4xx":sum(400<=e["status"]<500 for e in requests),
            "5xx":sum(500<=e["status"]<600 for e in requests),
            "handled_failures":sum(e.get("event")=="handled_failure" for e in events),
            "unhandled_failures":sum(e.get("event")=="unhandled_failure" for e in events),
            "p95_ms":percentile95(durations)}


def run(port, log_file):
    marker = "QA_PRIVATE_SENTINEL_" + secrets.token_hex(12)
    cases = [
        ("Liveness", "/health/live", "GET", None, 200, "health_live"),
        ("Readiness", "/health/ready", "GET", None, 200, "health_ready"),
        ("Unknown route", "/__missing_"+marker+"?secret="+marker, "GET", None, 404, "unmatched"),
        ("Disallowed method", "/logout", "GET", None, 405, "unmatched"),
        ("Missing CSRF token", "/logout", "POST", ("ignored="+marker).encode(), 403, "auth.logout"),
    ]
    results=[]
    ids={}
    for label,route,method,data,expected,endpoint in cases:
        status, headers, body = probe(port, route, method, data)
        rid=headers.get("x-request-id")
        valid=(status==expected and isinstance(rid,str) and bool(ID.fullmatch(rid)) and rid not in ids)
        if valid:
            ids[rid]=(expected,endpoint,method)
        results.append(valid)
        print(("PASS" if valid else "FAIL")+" | "+label+" status and unique request ID")
        if expected in (404,405,403):
            safe=marker.encode() not in body and b"Traceback" not in body and rid is not None and rid.encode() in body
            preserved=expected!=405 or "POST" in headers.get("allow","")
            results.append(safe and preserved)
            print(("PASS" if safe and preserved else "FAIL")+" | Generic error page and protocol headers")
    events=list(read_events(log_file))
    matching=[e for e in events if e.get("event")=="request" and e.get("request_id") in ids]
    actual={e["request_id"]:(e.get("status"),e.get("endpoint"),e.get("method")) for e in matching}
    correlated=actual==ids and len(matching)==len(cases) and len(ids)==len(cases)
    results.append(correlated)
    print(("PASS" if correlated else "FAIL")+" | Request IDs correlate with structured events")
    safe=correlated and all(marker not in json.dumps(e) for e in events)
    results.append(safe)
    print(("PASS" if safe else "FAIL")+" | Synthetic private marker absent from structured log")
    print("Retained log summary (includes prior runs; not an uptime SLA): "+json.dumps(summarize(events)))
    print(f"Summary: {sum(results)} PASS, {len(results)-sum(results)} FAIL")
    return all(results)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port",type=int,default=5008)
    parser.add_argument("--log-file",type=Path,required=True)
    args=parser.parse_args()
    if not 1024<=args.port<=65535:
        parser.error("Use a local unprivileged port")
    if not args.log_file.is_file():
        parser.error("Start WSGI with the same --log-file first")
    try:
        return 0 if run(args.port,args.log_file) else 1
    except Exception:
        print("FAIL | Could not complete the local monitoring rehearsal. Verify listener and log path.")
        return 1


if __name__=="__main__":
    raise SystemExit(main())
