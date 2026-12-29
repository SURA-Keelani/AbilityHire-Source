import unittest
from unittest.mock import MagicMock, patch
from website import create_app


class DashboardRoutes(unittest.TestCase):
    def setUp(self):
        self.app=create_app({"TESTING":True,"SECRET_KEY":"test-only"})
        self.client=self.app.test_client()

    def login(self,role):
        with self.client.session_transaction() as session:
            session["role"]=role
            session["user_id"]=7

    def test_dashboard_blocks_seeker(self):
        self.login("seeker")
        with patch("website.views.mysql") as db:
            self.assertEqual(self.client.get("/publisherdashboard").status_code,302)
            db.connection.cursor.assert_not_called()

    def test_dashboard_aggregate_data_and_owner_scope(self):
        self.login("publisher")
        with patch("website.views.mysql") as db:
            cur=MagicMock()
            cur.fetchone.side_effect=[{"fname":"Demo"},{"job_count":1,"open_jobs_count":1}]
            cur.fetchall.side_effect=[[{"application_status":"under_review","total":1}],
                [{"jobID":14,"jobtitle":"ML Engineer","city":"Irbid","status":"Open","applicant_count":1}],
                [{"fname":"Test","lname":"Applicant","jobtitle":"ML Engineer","application_status":"under_review","applied_date":"2026-12-27","updated_at":None}]]
            other=MagicMock();other.fetchone.return_value=(0,)
            db.connection.cursor.side_effect=[cur,other,other]
            response=self.client.get("/publisherdashboard")
        self.assertEqual(response.status_code,200)
        self.assertIn(b"Hiring pipeline",response.data)
        self.assertIn(b"Under review",response.data)
        self.assertIn(b"ML Engineer",response.data)
        self.assertEqual(response.headers["Cache-Control"],"no-store")
        self.assertEqual(len(cur.execute.call_args_list),5)
        for call in cur.execute.call_args_list:
            self.assertIn("publisherID=%s",call.args[0])
            self.assertEqual(call.args[1],(7,))

    def test_applicants_filter_is_owner_scoped(self):
        self.login("publisher")
        with patch("website.views.mysql") as db:
            cur=MagicMock();cur.fetchall.side_effect=[[{"jobID":14,"jobtitle":"ML Engineer"}],[]]
            other=MagicMock();other.fetchone.return_value=(0,)
            db.connection.cursor.side_effect=[cur,other,other]
            response=self.client.get("/applicants?job=14&status=under_review")
        self.assertEqual(response.status_code,200)
        sql,params=cur.execute.call_args.args
        self.assertIn("WHERE j.publisherID=%s",sql)
        self.assertIn("AND a.jobID=%s",sql)
        self.assertEqual(params,(7,14,"under_review"))
        self.assertIn(b"No applications match these filters",response.data)


if __name__ == "__main__":
    unittest.main()
