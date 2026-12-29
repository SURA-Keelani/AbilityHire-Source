"""Exercise the actual middleware; old isolated route tests keep mocked sessions."""
import re
import unittest
from pathlib import Path
from unittest.mock import patch
from werkzeug.datastructures import MultiDict
from website import create_app

HEADERS = {"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"}


class FormCSRFRoutes(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECURITY_TESTING": True, "SECRET_KEY": "test-only"})
        self.client = self.app.test_client()

    def token(self, client):
        result = client.get("/login")
        self.assertEqual(result.status_code, 200)
        with client.session_transaction() as session:
            value = session["_form_csrf"]
        self.assertIn(('name="form_csrf" value="' + value + '"').encode(), result.data)
        return value

    def test_missing_and_wrong_tokens_rejected_before_db(self):
        self.token(self.client)
        with patch("website.auth.mysql") as db:
            for data in ({}, {"form_csrf": "wrong"}, {"form_csrf": "b"*43}):
                result = self.client.post("/login", data=data, headers=HEADERS)
                self.assertEqual(result.status_code, 403)
            db.connection.cursor.assert_not_called()

    def test_duplicate_tokens_rejected(self):
        token = self.token(self.client)
        result = self.client.post("/logout", data=MultiDict([("form_csrf", token), ("form_csrf", token)]), headers=HEADERS)
        self.assertEqual(result.status_code, 403)

    def test_token_from_another_session_rejected(self):
        other = self.app.test_client()
        token = self.token(other)
        self.token(self.client)
        result = self.client.post("/logout", data={"form_csrf": token}, headers=HEADERS)
        self.assertEqual(result.status_code, 403)

    def test_logout_rotates_token(self):
        token = self.token(self.client)
        result = self.client.post("/logout", data={"form_csrf": token}, headers=HEADERS)
        self.assertEqual(result.status_code, 302)
        self.assertEqual(self.client.post("/logout", data={"form_csrf": token}, headers=HEADERS).status_code, 403)
        self.assertNotEqual(self.token(self.client), token)

    def test_valid_guest_token_still_requires_authentication(self):
        token = self.token(self.client)
        with patch("website.views.mysql") as db:
            response = self.client.post("/apply_job", data={"form_csrf": token}, headers=HEADERS)
            self.assertEqual(response.status_code, 302)
            self.assertIn("/login", response.location)
            db.connection.cursor.assert_not_called()

    def test_cross_site_request_rejected_even_with_valid_token(self):
        token = self.token(self.client)
        result = self.client.post("/logout", data={"form_csrf": token},
                                  headers={"Origin": "https://untrusted.example", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(result.status_code, 403)

    def test_cv_body_bounded_before_parsing(self):
        token = self.token(self.client)
        response = self.client.post("/job-matching/cv", data={"form_csrf": token, "padding": "x"*(2*1024*1024+65536)},
                                    headers=HEADERS)
        self.assertEqual(response.status_code, 413)


class FormTemplateCoverage(unittest.TestCase):
    def test_active_post_forms_include_token_not_get_forms(self):
        root = Path(__file__).resolve().parents[1] / "website" / "templates"
        names = ("base", "favorites", "publisherinfo", "applicants", "public_jobs", "editjob",
                 "forget_password", "job_matching", "setting", "reset_password", "login",
                 "admin_dashboard", "seekerinfo", "editprofile", "seekerdashboard", "admin_login",
                 "signup", "PostJobs", "editpublisherprofile", "notifications", "home", "accessibility_map")
        for name in names:
            source = (root / (name + ".html")).read_text(encoding="utf-8")
            for form in re.finditer(r"<form\b[^>]*>.*?</form\s*>", source, re.I|re.S):
                opening = form.group(0).split(">", 1)[0]
                is_post = bool(re.search(r"""\bmethod\s*=\s*["']post["']""", opening, re.I))
                self.assertEqual("form_csrf_token()" in form.group(0), is_post, name)
