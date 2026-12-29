"""Dependency-free checks for the shared security helpers."""
import importlib.util
from pathlib import Path
import unittest
spec=importlib.util.spec_from_file_location("security_helpers",Path(__file__).resolve().parents[1]/"website"/"security.py")
security=importlib.util.module_from_spec(spec)
spec.loader.exec_module(security)

class SecurityTests(unittest.TestCase):
    def test_cross_origin_rejected(self):
        host="http://127.0.0.1:5000/"
        self.assertTrue(security.same_origin_request(host,"http://127.0.0.1:5000",None,"same-origin"))
        self.assertFalse(security.same_origin_request(host,"https://example.org",None,"cross-site"))
        self.assertFalse(security.same_origin_request(host,None,None,None))
        self.assertFalse(security.same_origin_request(host,"http://127.0.0.1:5001",None,"same-site"))
        self.assertFalse(security.same_origin_request(host,"null",None,None))
    def test_origin_fallback(self):
        host="https://example.org/"
        self.assertTrue(security.same_origin_request(host,None,"https://example.org/jobs",None))
        self.assertTrue(security.same_origin_request(host,"null",None,"same-origin"))
        self.assertFalse(security.same_origin_request(host,None,"https://example.org.evil.test/",None))
        self.assertFalse(security.same_origin_request(host,None,"https://example.org@evil.test/",None))
    def test_safe_redirect(self):
        host="https://example.org/"
        for unsafe in ("//evil.test","https://evil.test","https://example.org@evil.test","/\\evil.test","\n//evil.test","https://example.org//evil.test"):
            self.assertEqual(security.safe_return(unsafe,host,"/jobs"),"/jobs")
        self.assertEqual(security.safe_return("https://example.org/jobs?q=test",host,"/"),"/jobs?q=test")
    def test_rate_window_and_bound(self):
        limiter=security.LocalRateLimiter(max_buckets=2,window=10)
        self.assertTrue(limiter.allow("x",2,now=0))
        self.assertTrue(limiter.allow("x",2,now=1))
        self.assertFalse(limiter.allow("x",2,now=2))
        self.assertTrue(limiter.allow("x",2,now=10))
        limiter.allow("y",2,now=10);limiter.allow("z",2,now=10)
        self.assertEqual(len(limiter.buckets),2)
    def test_token_digest(self):
        self.assertTrue(security.valid_token("a"*43))
        for value in (None,"", "a"*42,"ع"*43,"!"*43):
            self.assertFalse(security.valid_token(value))
        self.assertEqual(len(security.digest("a"*43)),64)
