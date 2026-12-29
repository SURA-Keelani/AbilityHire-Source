import unittest
from unittest.mock import patch
from website import create_app


class ObservabilityRouteTests(unittest.TestCase):
    def setUp(self):
        self.app=create_app({"TESTING":True,"PROPAGATE_EXCEPTIONS":False,
                             "SECURITY_TESTING":True,"SECRET_KEY":"test-only"})
        @self.app.get("/qa-failure")
        def qa_failure():
            raise RuntimeError("SECRET_EXCEPTION_TEXT")
        self.client=self.app.test_client()

    def test_request_id_and_privacy(self):
        with patch("website.observability.emit") as emit:
            a=self.client.get("/private-secret-path?password=SECRET_VALUE",
                              headers={"X-Request-ID":"caller-controlled"})
            b=self.client.get("/health/live")
        self.assertEqual(a.status_code,404)
        self.assertNotEqual(a.headers["X-Request-ID"],b.headers["X-Request-ID"])
        self.assertNotEqual(a.headers["X-Request-ID"],"caller-controlled")
        self.assertIn(a.headers["X-Request-ID"].encode(),a.data)
        self.assertNotIn(b"SECRET_VALUE",a.data)
        self.assertNotIn("private-secret-path",str(emit.call_args_list))
        self.assertNotIn("SECRET_VALUE",str(emit.call_args_list))

    def test_unhandled_error_is_generic(self):
        with patch("website.observability.emit") as emit:
            result=self.client.get("/qa-failure?lang=ar")
        self.assertEqual(result.status_code,500)
        self.assertIn(b'lang="ar"',result.data)
        self.assertNotIn(b"SECRET_EXCEPTION_TEXT",result.data)
        self.assertNotIn("SECRET_EXCEPTION_TEXT",str(emit.call_args_list))
        self.assertTrue(any(call.args==("unhandled_failure",) for call in emit.call_args_list))
        self.assertIn("no-store",result.headers["Cache-Control"])

    def test_protocol_headers_and_csrf(self):
        response=self.client.get("/logout")
        self.assertEqual(response.status_code,405)
        self.assertIn("POST",response.headers["Allow"])
        self.assertEqual(self.client.post("/logout").status_code,403)

    def test_handled_database_error_logged_without_secret(self):
        # Patch the name used by api_cities, not the package export.
        with patch("website.views.mysql") as db, patch("website.observability.emit") as emit:
            db.connection.cursor.side_effect=RuntimeError("SECRET_DATABASE")
            response=self.client.get("/api/cities")
            db.connection.cursor.assert_called_once_with()
        self.assertNotIn(b"SECRET_DATABASE",response.data)
        self.assertEqual(response.status_code,500)
        self.assertTrue(any(call.args==("handled_failure",) for call in emit.call_args_list))
        self.assertNotIn("SECRET_DATABASE",str(emit.call_args_list))
