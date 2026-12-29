"""Regression checks for the reviewed Bandit findings."""
import unittest
from unittest.mock import Mock, patch

from website import create_app
from website.auth import account_rows
from website.accommodations import filter_sql
from website.employer_dashboard import filter_applicants
from website.moderation import public_visibility


class SQLBoundaryTests(unittest.TestCase):
    def test_account_lookup_uses_fixed_identifiers_and_bound_email(self):
        cursor = Mock()
        cursor.fetchone.return_value = None
        email = "o'reilly@example.invalid"
        self.assertEqual(account_rows(cursor, email, with_password=True, lock=True), [])
        calls = cursor.execute.call_args_list
        self.assertEqual(len(calls), 2)
        for call, table, key in zip(calls, ("jobseeker", "jobpublisher"), ("seekerID", "publisherID")):
            sql, params = call.args
            self.assertEqual(sql, f"SELECT {key},fname,password FROM {table} WHERE email=%s FOR UPDATE")
            self.assertEqual(params, (email,))
            self.assertNotIn(email, sql)

    def test_accommodation_clause_binds_values_and_rejects_unknown(self):
        clause, params = filter_sql(["remote", "screen_reader"])
        self.assertEqual(clause.count("%s"), 2)
        self.assertEqual(params, ["remote", "screen_reader"])
        self.assertNotIn("remote", clause)
        with self.assertRaises(ValueError):
            filter_sql(["unknown'feature"])

    def test_moderation_alias_is_allowlisted(self):
        self.assertIn("m.jobID=j.jobID", public_visibility("j"))
        with self.assertRaises(ValueError):
            public_visibility("untrusted alias")

    def test_applicant_filter_binds_values(self):
        clause, params = filter_applicants(42, "under_review")
        self.assertEqual(clause.count("%s"), 2)
        self.assertEqual(params, [42, "under_review"])
        self.assertNotIn("under_review", clause)


class AuditRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app({"TESTING": True, "SECRET_KEY": "test-only"}).test_client()

    def test_job_search_terms_are_bound_parameters(self):
        title, city = "O'Reilly", "City'Centre"
        with patch("website.views.mysql") as db:
            cursor = db.connection.cursor.return_value
            cursor.fetchall.return_value = []
            response = self.client.get("/jobs", query_string={"q": title, "location": city})
        self.assertEqual(response.status_code, 200)
        sql, params = cursor.execute.call_args.args
        self.assertNotIn(title, sql)
        self.assertNotIn(city, sql)
        self.assertEqual(params, [f"%{title}%", f"%{title}%", f"%{city}%"])
        self.assertIn("is_hidden=1", sql)

    def test_empty_or_oversized_ordinary_password_rejected(self):
        with patch("website.auth.mysql") as db:
            for password in ("", "x" * 257):
                with self.subTest(length=len(password)):
                    response = self.client.post("/login", data={"email": "test@example.invalid", "password": password})
                    self.assertEqual(response.status_code, 302)
                    with self.client.session_transaction() as sess:
                        self.assertNotIn("account_session", sess)
            db.connection.cursor.assert_not_called()

    def test_invalid_admin_password_cannot_authenticate_even_if_hash_matches(self):
        with self.client.session_transaction() as sess:
            sess["admin_csrf"] = "test-token"
        with patch("website.admin.mysql") as db, patch("website.admin.check_password_hash", return_value=True) as check:
            cursor = db.connection.cursor.return_value
            cursor.fetchone.return_value = {"admin_id": 1, "username": "demo",
                "password_hash": "unused-test-hash", "active": True, "locked": False,
                "failed_attempts": 0}
            for password in ("", "x" * 257):
                response = self.client.post("/admin/login", data={
                    "username": "demo", "password": password, "admin_csrf": "test-token"})
                self.assertEqual(response.status_code, 302)
                with self.client.session_transaction() as sess:
                    self.assertNotIn("admin_session", sess)
            check.assert_not_called()
            self.assertIn("failed_attempts", cursor.execute.call_args.args[0])
            self.assertNotIn("session_digest", cursor.execute.call_args.args[0])
