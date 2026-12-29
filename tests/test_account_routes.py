"""Role isolation and application alert regression tests (mocked database)."""
import unittest
from unittest.mock import patch
from website import create_app

class AccountRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test-only"})
        self.client = self.app.test_client()

    def login(self, role):
        with self.client.session_transaction() as session:
            session["user_id"] = 1
            session["role"] = role

    def test_profile_role_isolation(self):
        self.login("publisher")
        with patch("website.views.mysql") as db:
            self.assertEqual(self.client.get("/profile").status_code, 302)
            self.assertEqual(self.client.post("/editprofile").status_code, 302)
            db.connection.cursor.assert_not_called()

    def test_seeker_notification_queries_are_role_scoped(self):
        self.login("seeker")
        with self.client.session_transaction() as session:
            session["tracking_token"] = "test-token"
        with patch("website.views.mysql") as db:
            cur = db.connection.cursor.return_value
            cur.fetchone.return_value = (0,)
            self.assertEqual(self.client.get("/notifications/count").json, {"unread_count": 0})
            self.assertEqual(self.client.post("/notifications/mark_all_read", data={"tracking_token":"test-token"}).status_code, 302)
            for call in cur.execute.call_args_list:
                self.assertIn("application_status_events", call.args[0])
                self.assertNotIn("FROM notifications", call.args[0])

    def test_application_adds_owner_notification(self):
        self.login("seeker")
        with patch("website.views.mysql") as db:
            cur = db.connection.cursor.return_value
            cur.fetchone.side_effect = [(7,), None, (1,)]
            response = self.client.post("/apply_job", data={"job_id": "12"})
            self.assertEqual(response.status_code, 302)
            queries = [call.args for call in cur.execute.call_args_list]
            inserts = [args for args in queries if "INSERT INTO notifications" in args[0]]
            self.assertEqual(len(inserts), 1)
            self.assertEqual(inserts[0][1][:3], (1, 7, "12"))
            db.connection.commit.assert_called_once()

    def test_duplicate_does_not_notify(self):
        self.login("seeker")
        with patch("website.views.mysql") as db:
            cur = db.connection.cursor.return_value
            cur.fetchone.side_effect = [(7,), (1,)]
            self.client.post("/apply_job", data={"job_id": "12"})
            self.assertFalse(any("INSERT" in call.args[0] for call in cur.execute.call_args_list))
            db.connection.rollback.assert_called_once()

if __name__ == "__main__":
    unittest.main()
