"""Dependency-free regressions for the fixed local workload and metrics."""
import contextlib
import io
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs
from performance_qa import (MARKER, MARKER_PATH, PAGES, Sample, percentile,
                            stats, matching_outcome, matching_sample, request_local,
                            preflight, run)
from web_security_audit import Response


def response(body, status=200, cookies=()):
    if isinstance(body, dict):
        body = json.dumps(body)
    return Response(status, {}, cookies, body.encode("utf-8"))


class PerformanceTests(unittest.TestCase):
    def test_nearest_rank_and_empty(self):
        self.assertEqual(percentile(list(range(1, 21)), .95), 19)
        self.assertEqual(percentile([40, 10, 20], .50), 20)
        self.assertIsNone(percentile([], .95))

    def test_failures_and_fallback_excluded_from_latency_and_throughput(self):
        values = [Sample("x", .01, "OK"), Sample("x", .5, "OK"),
                  Sample("x", 90, "FAIL"), Sample("x", 20, "FALLBACK")]
        summary = stats(values, 2)
        self.assertEqual((summary["ok"], summary["fail"], summary["fallback"]), (2, 1, 1))
        self.assertEqual(summary["p95"], 500)
        self.assertEqual(summary["rps"], 1.0)

    def test_ordinary_service_stops_before_load(self):
        with patch("performance_qa.batch") as batch, contextlib.redirect_stdout(io.StringIO()):
            result = run(5004, lambda *args: response({"status": "ok"}))
        self.assertEqual(result, 1)
        batch.assert_not_called()

    def test_marker_and_fixture_required(self):
        def fake(port, path):
            return response({MARKER_PATH: MARKER, "/health/live": {"status": "ok"},
                             "/health/ready": {"status": "ready"}, "/jobs": "QA Job 1"}[path])
        self.assertFalse(preflight(5004, fake))

    def test_redirect_and_non_workload_rejected(self):
        with patch("performance_qa.HTTPConnection") as connection:
            for path, method in (("https://external.invalid", "GET"), ("/login", "POST"), ("/jobs", "POST")):
                with self.assertRaises(ValueError):
                    request_local(5004, path, method)
            connection.assert_not_called()

    def test_semantic_fallback_is_not_success(self):
        result = response("Machine Learning Engineer 6 jobs compared · Keyword matching "
                          "Semantic model unavailable. Showing keyword matching instead.")
        self.assertEqual(matching_outcome(result, "semantic"), "FALLBACK")
        self.assertEqual(matching_outcome(result, "lexical"), "OK")
        self.assertEqual(matching_outcome(response("Machine Learning Engineer 6 jobs compared · Semantic AI"), "semantic"), "OK")
        self.assertEqual(matching_outcome(response("Semantic AI"), "semantic"), "FAIL")

    def test_anonymous_matching_form_and_post(self):
        token = "a" * 43
        def fake(port, path, method="GET", headers=None, body=None, timeout=15):
            self.assertEqual(path, "/job-matching")
            if method == "GET":
                return response(f'<input name="form_csrf" value="{token}">',
                                cookies=("session=synthetic; HttpOnly; SameSite=Lax",))
            self.assertEqual(headers["Origin"], "http://127.0.0.1:5004")
            self.assertEqual(headers["Cookie"], "session=synthetic")
            self.assertEqual(parse_qs(body), {"form_csrf": [token], "skills": ["Python, SQL"],
                                              "mode": ["demo"], "method": ["lexical"]})
            return response("Machine Learning Engineer 6 jobs compared · Keyword matching")
        self.assertEqual(matching_sample(5004, "lexical", fake).outcome, "OK")

    def test_bounded_full_workload(self):
        token = "a" * 43
        posts = []
        def fake(port, path, method="GET", headers=None, body=None, timeout=15):
            if path == MARKER_PATH:
                return response(MARKER)
            if path == "/health/live":
                return response({"status": "ok"})
            if path == "/health/ready":
                return response({"status": "ready"})
            if path == "/job-matching":
                if method == "POST":
                    selected = parse_qs(body)["method"][0]
                    posts.append(selected)
                    label = "Semantic AI" if selected == "semantic" else "Keyword matching"
                    return response("Machine Learning Engineer 6 jobs compared · " + label)
                return response(f'<input name="form_csrf" value="{token}">',
                                cookies=("session=synthetic;",))
            return response("AbilityHire QA Job 1 QA Job 2")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(run(5004, fake), 0)
        self.assertEqual(posts.count("lexical"), 12)
        self.assertEqual(posts.count("semantic"), 11)
        self.assertIn("8 PASS, 0 REVIEW, 0 FAIL", output.getvalue())


if __name__ == "__main__":
    unittest.main()
