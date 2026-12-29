"""Exercise enabled middleware and route handlers, with a fake DB and fictional PDFs.

No network requests, real accounts, CVs, or database mutations.
"""
import secrets
import unittest
from io import BytesIO
from unittest.mock import Mock, PropertyMock, patch
from werkzeug.datastructures import MultiDict
from werkzeug.security import generate_password_hash

from website import create_app, mysql
from website.security import digest
from website.cv_skills import MAX_CV_BYTES
from test_cv_skills import sample_pdf

HEADERS = {"Origin": "http://localhost", "Sec-Fetch-Site": "same-origin"}
PASSWORD = "Fictional-test-only-123!"


class RoleBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECURITY_TESTING": True,
                               "SECRET_KEY": "isolated-test-key"})
        self.client = self.app.test_client()
        self.db = Mock()
        self.cur = self.db.cursor.return_value
        patcher = patch.object(type(mysql), "connection", new_callable=PropertyMock,
                               return_value=self.db)
        patcher.start()
        self.addCleanup(patcher.stop)

    def login(self, role):
        self.assertEqual(self.client.get("/login").status_code, 200)
        with self.client.session_transaction() as sess:
            token = sess["_form_csrf"]
        account = (7, "Fictional", generate_password_hash(PASSWORD))
        self.cur.fetchone.side_effect = [account, None] if role == "seeker" else [None, account]
        result = self.client.post("/login", headers=HEADERS,
                                  data={"form_csrf": token, "email": "test@example.invalid",
                                        "password": PASSWORD, "role": "admin"})
        self.assertEqual(result.status_code, 302)
        with self.client.session_transaction() as sess:
            self.assertEqual(sess["role"], role)
            self.assertEqual(sess["user_id"], 7)
            self.account_token = sess["account_session"]
            self.assertNotIn("_form_csrf", sess)
            self.form_token = secrets.token_urlsafe(32)
            sess["_form_csrf"] = self.form_token
        self.db.reset_mock()
        self.cur.fetchone.side_effect = None
        self.cur.fetchone.return_value = (1,)

    def post(self, path, **data):
        return self.client.post(path, headers=HEADERS,
                                data={"form_csrf": self.form_token, **data})

    def assert_only_session_query(self, role):
        self.cur.execute.assert_called_once()
        sql, params = self.cur.execute.call_args.args
        self.assertIn("FROM account_sessions", sql)
        self.assertEqual(params, (digest(self.account_token), role, 7))
        self.db.commit.assert_not_called()

    def test_seeker_cannot_access_employer_pages_or_mutations(self):
        self.login("seeker")
        for path in ("/publisherdashboard", "/postjobs", "/applicants", "/edit_job/99"):
            with self.subTest(path=path):
                self.db.reset_mock()
                self.assertEqual(self.client.get(path).status_code, 302)
                self.assert_only_session_query("seeker")
        for path in ("/postjobs", "/delete_job", "/applicants/status", "/edit_job/99"):
            with self.subTest(path=path):
                self.db.reset_mock()
                self.assertEqual(self.post(path, job_id="99").status_code, 302)
                self.assert_only_session_query("seeker")

    def test_publisher_cannot_access_seeker_pages_or_apply(self):
        self.login("publisher")
        for path in ("/seekerdashboard", "/my-applications"):
            with self.subTest(path=path):
                self.db.reset_mock()
                self.assertEqual(self.client.get(path).status_code, 302)
                self.assert_only_session_query("publisher")
        self.db.reset_mock()
        self.assertEqual(self.post("/apply_job", job_id="99").status_code, 302)
        self.assert_only_session_query("publisher")

    def test_ordinary_account_cannot_moderate(self):
        for role in ("seeker", "publisher"):
            with self.subTest(role=role):
                self.client = self.app.test_client()
                self.login(role)
                self.assertEqual(self.client.get("/admin/").status_code, 403)
                self.assert_only_session_query(role)
                self.db.reset_mock()
                self.assertEqual(self.post("/admin/jobs/99/moderate", action="hide").status_code, 403)
                self.assert_only_session_query(role)

    def test_expired_account_session_cannot_mutate(self):
        self.login("publisher")
        self.cur.fetchone.return_value = None
        self.assertEqual(self.post("/delete_job", job_id="99").status_code, 302)
        self.assert_only_session_query("publisher")
        with self.client.session_transaction() as sess:
            self.assertNotIn("user_id", sess)

    def test_cross_owner_edit_stops_before_mutation(self):
        self.login("publisher")
        self.cur.fetchone.side_effect = [(1,), None]
        self.assertEqual(self.post("/edit_job/99", publisherid="99").status_code, 302)
        self.assertEqual(self.cur.execute.call_count, 2)
        sql, params = self.cur.execute.call_args.args
        self.assertIn("WHERE jobID=%s AND publisherid=%s", sql)
        self.assertEqual(params, (99, 7))
        self.db.commit.assert_not_called()

    def test_cross_owner_status_update_cannot_write(self):
        self.login("publisher")
        tracking = secrets.token_urlsafe(32)
        with self.client.session_transaction() as sess:
            sess["tracking_token"] = tracking
        self.cur.fetchone.side_effect = [(1,), None]
        response = self.post("/applicants/status", job_id="99", seeker_id="3",
                             tracking_token=tracking, status="under_review")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.cur.execute.call_count, 2)
        sql, params = self.cur.execute.call_args.args
        self.assertIn("WHERE jobID=%s AND publisherID=%s", sql)
        self.assertEqual(params, (99, 7))
        self.db.commit.assert_not_called()
        self.db.rollback.assert_called_once()

    def test_cross_owner_delete_is_not_reported_as_success(self):
        self.login("publisher")
        self.cur.rowcount = 0
        self.assertEqual(self.post("/delete_job", job_id="99", publisherid="99").status_code, 302)
        sql, params = self.cur.execute.call_args.args
        self.assertIn("WHERE jobID = %s AND publisherid = %s", sql)
        self.assertEqual(params, (99, 7))
        self.db.commit.assert_not_called()
        self.db.rollback.assert_called_once()
        with self.client.session_transaction() as sess:
            self.assertIn(("warning", "Job not found or you do not have permission."), sess["_flashes"])

    def test_owner_delete_commits_once(self):
        self.login("publisher")
        self.cur.rowcount = 1
        self.assertEqual(self.post("/delete_job", job_id="12").status_code, 302)
        self.assertEqual(self.cur.execute.call_args.args[1], (12, 7))
        self.db.commit.assert_called_once()

    def test_admin_mutation_requires_both_csrf_checks(self):
        form_token = secrets.token_urlsafe(32)
        with self.client.session_transaction() as sess:
            sess.update(role="admin", admin_id=9, admin_session=secrets.token_urlsafe(32),
                        _form_csrf=form_token, admin_csrf=secrets.token_urlsafe(32))
        self.cur.fetchone.return_value = {"admin_id": 9, "username": "fictional"}
        result = self.client.post("/admin/jobs/99/moderate", headers=HEADERS,
                                  data={"form_csrf": form_token, "action": "hide"})
        self.assertEqual(result.status_code, 403)
        self.cur.execute.assert_called_once()
        self.db.commit.assert_not_called()

    def test_admin_routes_require_valid_admin_session(self):
        with self.client.session_transaction() as sess:
            sess.update(role="admin", admin_id=9, admin_session=secrets.token_urlsafe(32),
                        _form_csrf=secrets.token_urlsafe(32), admin_csrf=secrets.token_urlsafe(32))
        self.cur.fetchone.return_value = None
        result = self.client.get("/admin/")
        self.assertEqual(result.status_code, 302)
        self.assertIn("/admin/login", result.location)
        self.db.commit.assert_not_called()


class CVUploadBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECURITY_TESTING": True,
                               "SECRET_KEY": "isolated-test-key"})
        self.client = self.app.test_client()
        self.assertEqual(self.client.get("/login").status_code, 200)
        with self.client.session_transaction() as sess:
            self.form_token = sess["_form_csrf"]
        patcher = patch.object(type(mysql), "connection", new_callable=PropertyMock)
        self.connection = patcher.start()
        self.addCleanup(patcher.stop)

    def upload(self, data, filename="fictional.pdf", mime="application/pdf", token=True):
        fields = {"cv": (BytesIO(data), filename, mime)}
        if token:
            fields["form_csrf"] = self.form_token
        return self.client.post("/job-matching/cv", headers=HEADERS, data=fields)

    def test_missing_csrf_blocks_before_pdf_parser(self):
        with patch("website.cv_skills.extract_cv_skills") as extract:
            self.assertEqual(self.upload(b"%PDF-test", token=False).status_code, 403)
            extract.assert_not_called()

    def test_spoofed_pdf_signature_refused(self):
        result = self.upload(b"Fictional not a PDF: Python and SQL")
        self.assertEqual(result.status_code, 200)
        self.assertIn(b"Unable to read this PDF", result.data)
        self.assertNotIn(b"Fictional not a PDF", result.data)

    def test_wrong_extension_refused_before_parser(self):
        with patch("website.cv_skills.extract_cv_skills") as extract:
            result = self.upload(b"%PDF-test", filename="fictional.txt")
            self.assertEqual(result.status_code, 200)
            self.assertIn(b"Unable to read this PDF", result.data)
            extract.assert_not_called()

    def test_multiple_files_refused_before_parser(self):
        fields = MultiDict([("form_csrf", self.form_token),
                            ("cv", (BytesIO(b"%PDF-one"), "one.pdf")),
                            ("cv", (BytesIO(b"%PDF-two"), "two.pdf"))])
        with patch("website.cv_skills.extract_cv_skills") as extract:
            result = self.client.post("/job-matching/cv", data=fields, headers=HEADERS)
            self.assertEqual(result.status_code, 200)
            self.assertIn(b"Choose only one PDF", result.data)
            extract.assert_not_called()

    def test_oversize_file_and_body(self):
        result = self.upload(b"x" * (MAX_CV_BYTES + 1))
        self.assertEqual(result.status_code, 200)
        self.assertIn(b"Select a PDF smaller than 2 MB", result.data)
        self.assertEqual(self.upload(b"x" * (MAX_CV_BYTES + 65536)).status_code, 413)

    def test_real_pdf_extracts_only_skills_without_persistence(self):
        # pypdf is mandatory for the release profile; fail if not installed.
        pdf = sample_pdf(text="FictionalPrivateMarker Python SQL")
        result = self.upload(pdf, filename="private-marker-name.pdf")
        self.assertEqual(result.status_code, 200)
        self.assertIn(b"Python, SQL", result.data)
        self.assertNotIn(b"FictionalPrivateMarker", result.data)
        self.assertNotIn(b"private-marker-name.pdf", result.data)
        self.assertEqual(result.headers["Cache-Control"], "no-store")
        with self.client.session_transaction() as sess:
            self.assertNotIn("Python", repr(dict(sess)))
            self.assertNotIn("FictionalPrivateMarker", repr(dict(sess)))
            self.assertNotIn("private-marker-name.pdf", repr(dict(sess)))
        self.connection.assert_not_called()

    def test_encrypted_and_too_many_pages_refused(self):
        for pdf, message in ((sample_pdf(encrypted=True), b"Password-protected PDFs"),
                             (sample_pdf(pages=6), b"between 1 and 5 pages")):
            with self.subTest(message=message):
                result = self.upload(pdf)
                self.assertEqual(result.status_code, 200)
                self.assertIn(message, result.data)


if __name__ == "__main__":
    unittest.main()
