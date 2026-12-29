"""Flask middleware tests; run in the project's virtual environment."""
import unittest
from website import create_app

class SecurityRouteTests(unittest.TestCase):
    def setUp(self):
        self.client=create_app({"TESTING":True,"SECURITY_TESTING":True,"SECRET_KEY":"test-only"}).test_client()
    def test_cross_site_posts_blocked(self):
        result=self.client.post("/logout",headers={"Origin":"https://untrusted.example","Sec-Fetch-Site":"cross-site"})
        self.assertEqual(result.status_code,403)
    def test_same_origin_logout(self):
        self.client.get("/login")
        with self.client.session_transaction() as sess:
            token=sess["_form_csrf"]
        result=self.client.post("/logout",data={"form_csrf":token},headers={"Origin":"http://localhost","Sec-Fetch-Site":"same-origin"})
        self.assertEqual(result.status_code,302)
        self.assertEqual(self.client.get("/logout").status_code,405)
    def test_forged_legacy_session_rejected(self):
        with self.client.session_transaction() as sess:
            sess.update(role="seeker",user_id=1)
        result=self.client.get("/seekerdashboard")
        self.assertEqual(result.status_code,302)
        self.assertIn("/login",result.location)
    def test_headers(self):
        response=self.client.get("/login")
        self.assertEqual(response.headers["X-Frame-Options"],"DENY")
        self.assertEqual(response.headers["X-Content-Type-Options"],"nosniff")
        self.assertIn("frame-ancestors 'none'",response.headers["Content-Security-Policy"])
        self.assertEqual(response.headers["Cache-Control"],"no-store")
