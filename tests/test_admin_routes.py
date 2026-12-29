import unittest
from unittest.mock import patch
from website import create_app

class AdminRoutesTests(unittest.TestCase):
    def setUp(self):
        self.app=create_app({"TESTING":True,"SECRET_KEY":"test-only"})
        self.client=self.app.test_client()

    def session_admin(self):
        with self.client.session_transaction() as session:
            session.update(role="admin",admin_id=5,admin_session="a"*43,admin_csrf="test-token")

    def test_guest_and_ordinary_roles_blocked(self):
        with patch("website.admin.mysql") as db:
            self.assertEqual(self.client.get("/admin/").status_code,302)
            for role in ("seeker","publisher"):
                with self.client.session_transaction() as session:
                    session.update(role=role,user_id=5)
                self.assertEqual(self.client.get("/admin/").status_code,403)
                self.assertEqual(self.client.post("/admin/jobs/1/moderate",data={"action":"hide","reason":"spam"}).status_code,403)
            db.connection.cursor.assert_not_called()

    def test_forged_or_expired_admin_session_rejected(self):
        self.session_admin()
        with patch("website.admin.mysql") as db:
            db.connection.cursor.return_value.fetchone.return_value=None
            self.assertEqual(self.client.get("/admin/").status_code,302)
            with self.client.session_transaction() as session:
                self.assertNotIn("admin_id",session)

    def test_csrf_rejected_before_mutation(self):
        self.session_admin()
        with patch("website.admin.mysql") as db:
            cur=db.connection.cursor.return_value
            cur.fetchone.return_value={"admin_id":5,"username":"demo"}
            self.assertEqual(self.client.post("/admin/jobs/1/moderate",data={"action":"hide","reason":"spam"}).status_code,403)
            self.assertEqual(cur.execute.call_count,1)
            db.connection.commit.assert_not_called()

    def test_hiding_is_audited_without_deleting_job(self):
        self.session_admin()
        with patch("website.admin.mysql") as db:
            cur=db.connection.cursor.return_value
            cur.fetchone.side_effect=[{"admin_id":5,"username":"demo"},(1,),None]
            response=self.client.post("/admin/jobs/1/moderate",data={"admin_csrf":"test-token","action":"hide","reason":"spam"})
            self.assertEqual(response.status_code,302)
            sql=" ".join(c.args[0] for c in cur.execute.call_args_list)
            self.assertIn("INSERT INTO job_moderation",sql)
            self.assertIn("INSERT INTO admin_audit_events",sql)
            self.assertNotIn("DELETE",sql)
            db.connection.commit.assert_called_once()

    def test_public_job_search_filters_hidden(self):
        with patch("website.views.mysql") as db:
            cur=db.connection.cursor.return_value
            cur.fetchall.return_value=[]
            self.assertEqual(self.client.get("/jobs").status_code,200)
            self.assertIn("job_moderation",cur.execute.call_args.args[0])
            self.assertIn("is_hidden=1",cur.execute.call_args.args[0])

    def test_guest_cannot_report(self):
        self.assertEqual(self.client.post("/jobs/1/report",data={"reason":"spam"}).status_code,302)
