"""Public upload is held until a dedicated OS permission/network sandbox exists."""
import unittest
from unittest.mock import patch
from website import create_app


class PDFReleaseHoldTests(unittest.TestCase):
    def test_production_hides_upload_and_rejects_direct_request(self):
        app = create_app({"TESTING": True, "SECURITY_TESTING": True,
                          "SECRET_KEY": "test-only", "ABILITYHIRE_ENV": "production",
                          "PUBLIC_BASE_URL": "https://qa.example.invalid",
                          "SESSION_COOKIE_SECURE": True})
        client = app.test_client()
        origin = "https://qa.example.invalid"
        page = client.get("/job-matching", base_url=origin)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(b"Import skills from a CV", page.data)
        self.assertIn(b"Your skills", page.data)
        with patch("website.cv_skills.extract_cv_skills") as extract:
            request = client.post("/job-matching/cv", base_url=origin,
                                  headers={"Origin": origin, "Sec-Fetch-Site": "same-origin"})
            self.assertEqual(request.status_code, 503)
            extract.assert_not_called()
