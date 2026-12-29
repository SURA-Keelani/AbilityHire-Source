import re
import unittest
from pathlib import Path
from website import create_app
from web_security_audit import Response, nonce_csp_matches


class CSPRoutes(unittest.TestCase):
    def test_nonce_matches_header_and_is_unique_per_request(self):
        client = create_app({"TESTING": True, "SECURITY_TESTING": True, "SECRET_KEY": "test-only"}).test_client()
        nonces = []
        for path in ("/login", "/login", "/forget_password"):
            result = client.get(path)
            self.assertEqual(result.status_code, 200)
            policy = result.headers["Content-Security-Policy"]
            self.assertNotIn("unsafe-inline", policy)
            self.assertNotIn("unsafe-eval", policy)
            self.assertTrue(nonce_csp_matches(Response(result.status_code,
                {"content-security-policy": policy}, (), result.data)))
            nonces.append(re.search(r"'nonce-([A-Za-z0-9_-]+)'", policy)[1])
        self.assertEqual(len(set(nonces)), len(nonces))


class CSPTemplateCoverage(unittest.TestCase):
    def test_maintained_templates_have_no_inline_script_style_handlers(self):
        root = Path(__file__).resolve().parents[1] / "website" / "templates"
        names = ("base", "accessibility_map", "forget_password", "favorites", "user_training",
                 "home", "employers", "public_jobs", "job_matching", "seekerdashboard",
                 "notifications", "my_applications", "applicants", "publisherdashboard",
                 "about", "setting", "publisherprofileaccount", "seekerprofileaccount",
                 "editpublisherprofile", "editprofile", "PostJobs", "editjob", "login",
                 "signup", "seekerinfo", "publisherinfo", "reset_password",
                 "admin_unavailable", "admin_login", "admin_dashboard")
        for name in names:
            source = (root / (name + ".html")).read_text(encoding="utf-8")
            for match in re.finditer(r"<[a-zA-Z][^>]*>", source):
                tag = match.group()
                self.assertNotRegex(tag, r"(?i)\s(?:on[a-z]+|style)\s*=")
                self.assertNotRegex(tag, r'''(?i)\s(?:href|src)\s*=\s*["']javascript:''')
                self.assertNotRegex(tag, r"(?i)^<style\b")
                if re.match(r"(?i)^<script\b", tag):
                    self.assertIn('nonce="{{ csp_nonce() }}"', tag, name)
                    self.assertIn("abilityhire.js", tag, name)
