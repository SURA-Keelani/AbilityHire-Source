import unittest
from unittest.mock import patch
from website import create_app
from website.health import TABLES


class HealthRouteTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app({"TESTING": True, "SECRET_KEY": "test-only"}).test_client()

    def test_liveness_is_independent_of_database(self):
        with patch("website.health.database_ready") as database:
            response = self.client.get("/health/live")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ok"})
        database.assert_not_called()

    def test_readiness_checks_all_migration_tables(self):
        with patch("website.mysql") as db:
            cursor = db.connection.cursor.return_value
            response = self.client.get("/health/ready")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json(), {"status": "ready"})
        self.assertEqual(cursor.execute.call_count, len(TABLES))
        cursor.close.assert_called_once()
        self.assertIn("no-store", response.headers["Cache-Control"])

    def test_database_errors_are_generic(self):
        with patch("website.mysql") as db:
            db.connection.cursor.return_value.execute.side_effect = RuntimeError("private database details")
            response = self.client.get("/health/ready")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json(), {"status": "not_ready"})
        self.assertNotIn(b"private database details", response.data)

    def test_cursor_close_failure_is_not_reported_as_ready(self):
        with patch("website.mysql") as db, self.assertLogs("website.health", level="WARNING") as logs:
            db.connection.cursor.return_value.close.side_effect = RuntimeError("private details")
            response = self.client.get("/health/ready")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.get_json(), {"status": "not_ready"})
        self.assertIn("cursor cleanup failed", " ".join(logs.output))
        self.assertNotIn("private details", " ".join(logs.output))


class ProductionOriginTests(unittest.TestCase):
    def test_production_accepts_only_canonical_https(self):
        env = {"ABILITYHIRE_ENV": "production", "SECRET_KEY": "test-only-0123456789-ABCDEFGHIJKLM",
               "MYSQL_USER": "abilityhire", "MYSQL_PASSWORD": "fake-test-password",
               "PUBLIC_BASE_URL": "https://jobs.example.org"}
        with patch.dict("os.environ", env):
            app = create_app({"TESTING": True})
        client = app.test_client()
        self.assertTrue(app.config["SESSION_COOKIE_SECURE"])
        self.assertEqual(client.get("/health/live", base_url="http://jobs.example.org").status_code, 400)
        self.assertEqual(client.get("/health/live", base_url="https://evil.example.org").status_code, 400)
        good = client.get("/health/live", base_url="https://jobs.example.org")
        self.assertEqual(good.status_code, 200)
        self.assertIn("max-age=", good.headers["Strict-Transport-Security"])
