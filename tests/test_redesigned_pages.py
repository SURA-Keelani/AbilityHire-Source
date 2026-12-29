"""Guest routes and language controls, using a mocked job query."""
import unittest
from unittest.mock import patch
from website import create_app


class RedesignedPageTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test-only-key"})
        self.client = self.app.test_client()

    def test_public_pages(self):
        for route in ("/", "/login", "/signup", "/about", "/employers"):
            with self.subTest(route=route):
                response = self.client.get(route)
                self.assertEqual(response.status_code, 200)
                self.assertIn(b"abilityhire.css", response.data)

    def test_arabic_locale(self):
        response = self.client.get("/?lang=ar")
        self.assertIn(b'lang="ar" dir="rtl"', response.data)
        self.assertIn(b'lang="ar" dir="rtl"', self.client.get("/about").data)

    def test_guest_job_board(self):
        with patch("website.views.mysql") as mock_mysql:
            cursor = mock_mysql.connection.cursor.return_value
            cursor.fetchall.return_value = []
            response = self.client.get("/jobs?q=Python&location=Amman")
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"No matching roles yet", response.data)
            self.assertIn("%Python%", cursor.execute.call_args.args[1])
            self.assertIn("%Amman%", cursor.execute.call_args.args[1])

    def test_public_apply_requires_login(self):
        response = self.client.post("/apply_job", data={"job_id": "1"})
        self.assertEqual(response.status_code, 302)

    def test_seeker_registration_no_document_upload(self):
        response = self.client.get("/seekerinfo")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'type="file"', response.data)


if __name__ == "__main__":
    unittest.main()
