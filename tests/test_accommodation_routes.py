import unittest
from unittest.mock import patch
from website import create_app


class AccommodationRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECRET_KEY":"test-only"})
        self.client = self.app.test_client()

    def login(self, role):
        with self.client.session_transaction() as session:
            session["user_id"] = 1
            session["role"] = role

    def test_job_board_filter(self):
        with patch("website.views.mysql") as db:
            cursor = db.connection.cursor.return_value
            cursor.fetchall.return_value = []
            response = self.client.post("/jobs",data={"accommodations":["remote","screen_reader"]})
        self.assertEqual(response.status_code, 200)
        sql, params = cursor.execute.call_args.args
        # Count accommodation predicates separately from the moderation guard.
        self.assertEqual(sql.count("AND EXISTS (SELECT 1 FROM job_accommodations a WHERE a.jobID=job.jobID AND a.feature=%s)"), 2)
        self.assertIn("NOT EXISTS (SELECT 1 FROM job_moderation m WHERE m.jobID=job.jobID AND m.is_hidden=1)", sql)
        self.assertEqual(params, ["remote","screen_reader"])
        self.assertIn(b'Workplace accommodations', response.data)

    def test_matching_demo_filter(self):
        response = self.client.post("/job-matching",data={
            "skills":"Python, SQL", "mode":"demo", "accommodations":"wheelchair_access"
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Data Engineering Trainee", response.data)
        self.assertNotIn(b"Machine Learning Engineer", response.data)

    def test_posting_saves_features(self):
        self.login("publisher")
        with patch("website.views.mysql") as db:
            cursor=db.connection.cursor.return_value
            cursor.lastrowid=14
            response=self.client.post("/postjobs",data={"jobTitle":"Example","jobDescription":"Python","city":"Irbid",
            "salary":"800","status":"Open","accommodations":["remote","screen_reader"]})
            self.assertEqual(response.status_code,302)
            self.assertEqual(cursor.executemany.call_args.args[1],[(14,"remote"),(14,"screen_reader")])
            db.connection.commit.assert_called_once()

    def test_edit_requires_ownership(self):
        self.login("publisher")
        with patch("website.views.mysql") as db:
            cur=db.connection.cursor.return_value
            cur.fetchone.return_value=None
            response=self.client.post("/edit_job/99",data={"accommodations":"remote"})
            self.assertEqual(response.status_code,302)
            self.assertEqual(cur.execute.call_count,1)
            self.assertIn("publisherid=%s",cur.execute.call_args.args[0])
            cur.executemany.assert_not_called()

    def test_edit_replaces_features_transactionally(self):
        self.login("publisher")
        with patch("website.views.mysql") as db:
            cur=db.connection.cursor.return_value
            cur.fetchone.return_value={"JobID":14}
            response=self.client.post("/edit_job/14",data={"jobTitle":"Example","jobDescription":"Python","city":"Irbid","salary":"800","status":"Open","accommodations":"flexible_hours"})
            self.assertEqual(response.status_code,302)
            self.assertEqual(cur.executemany.call_args.args[1],[(14,"flexible_hours")])
            db.connection.commit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
