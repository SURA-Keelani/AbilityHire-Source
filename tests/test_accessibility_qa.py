"""Verify only public QA routes and fictional matching can be exercised."""
import unittest
from accessibility_qa import PAGES, STATIC, MARKER_PATH, permits


class AccessibilityQATests(unittest.TestCase):
    def test_public_pages_and_fixed_assets_allowed(self):
        for path in PAGES | STATIC | {MARKER_PATH}:
            self.assertTrue(permits("GET", path), path)

    def test_no_login_upload_report_or_mutation(self):
        for path in ("/login", "/signup", "/forget_password", "/job-matching/cv",
                     "/apply_job", "/admin/jobs/1/moderate", "/delete_job", "/jobs"):
            self.assertFalse(permits("POST", path, "demo", "lexical"), path)

    def test_only_fictional_keyword_matching(self):
        self.assertTrue(permits("POST", "/job-matching", "demo", "lexical"))
        self.assertFalse(permits("POST", "/job-matching", "live", "lexical"))
        self.assertFalse(permits("POST", "/job-matching", "demo", "semantic"))

    def test_private_and_external_routes_denied(self):
        for path in ("/admin/", "/seekerdashboard", "/publisherdashboard",
                     "/static/unknown.js", "/logout", "https://external.invalid"):
            self.assertFalse(permits("GET", path), path)
