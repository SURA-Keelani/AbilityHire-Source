import unittest
from unittest.mock import patch
from website import create_app


class TrackingRouteTests(unittest.TestCase):
    def setUp(self):
        self.app=create_app({"TESTING":True,"SECRET_KEY":"test-only"})
        self.client=self.app.test_client()

    def login(self, role):
        with self.client.session_transaction() as session:
            session["user_id"]=7
            session["role"]=role
            session["tracking_token"]="test-token"

    def form(self):
        return {"job_id":"14","seeker_id":"3","status":"under_review","tracking_token":"test-token"}

    def test_seeker_cannot_update(self):
        self.login("seeker")
        with patch("website.views.mysql") as db:
            response=self.client.post("/applicants/status",data=self.form())
            self.assertEqual(response.status_code,302)
            db.connection.cursor.assert_not_called()

    def test_publisher_cannot_view_seeker_applications(self):
        self.login("publisher")
        with patch("website.views.mysql") as db:
            self.assertEqual(self.client.get("/my-applications").status_code,302)
            db.connection.cursor.assert_not_called()

    def test_missing_token_blocks_status_update(self):
        self.login("publisher")
        with patch("website.views.mysql") as db:
            self.client.post("/applicants/status",data={**self.form(),"tracking_token":""})
            db.connection.cursor.assert_not_called()

    def test_valid_update_commits_event(self):
        self.login("publisher")
        with patch("website.views.mysql") as db:
            cursor=db.connection.cursor.return_value
            cursor.fetchone.side_effect=[(14,),(1,),None]
            response=self.client.post("/applicants/status",data=self.form())
            self.assertEqual(response.status_code,302)
            db.connection.commit.assert_called_once()
            self.assertEqual(cursor.execute.call_args.args[1],(3,14,"under_review"))

    def test_other_publishers_job_rejected(self):
        self.login("publisher")
        with patch("website.views.mysql") as db:
            db.connection.cursor.return_value.fetchone.return_value=None
            self.client.post("/applicants/status",data=self.form())
            db.connection.commit.assert_not_called()
            db.connection.rollback.assert_called_once()

    def test_seeker_mark_read_scoped(self):
        self.login("seeker")
        with patch("website.views.mysql") as db:
            response=self.client.post("/notifications/mark_all_read",data={"tracking_token":"test-token"})
            self.assertEqual(response.status_code,302)
            query,params=db.connection.cursor.return_value.execute.call_args.args
            self.assertIn("UPDATE application_status_events",query)
            self.assertIn("e.seekerID=%s",query)
            self.assertEqual(params,(7,))


if __name__ == "__main__":
    unittest.main()
