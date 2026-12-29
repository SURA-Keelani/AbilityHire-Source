import unittest
from unittest.mock import patch
from website import create_app

class MapRoutesTests(unittest.TestCase):
    def setUp(self):
        self.client = create_app({"TESTING":True,"SECRET_KEY":"test-only"}).test_client()

    def test_map_public_data_and_opt_in(self):
        with patch("website.views.mysql") as db:
            cursor = db.connection.cursor.return_value
            cursor.fetchall.return_value = [dict(jobID=1,jobtitle="ML Engineer",city="irbid",accommodation_codes="remote,flexible_hours")]
            response = self.client.get("/accessibility_map?accommodations=remote")
            sql, params = cursor.execute.call_args.args
            self.assertIn("status = 'Open'",sql)
            self.assertNotIn("jobseeker",sql.lower())
            self.assertNotIn("jobpublisher",sql.lower())
            self.assertEqual(params,["remote"])
            self.assertEqual(response.status_code,200)
            self.assertIn(b"ML Engineer",response.data)
            self.assertNotIn(b"<iframe",response.data)
            response = self.client.get("/accessibility_map?city=irbid&map=1")
            self.assertIn(b"<iframe",response.data)
            self.assertIn(b"openstreetmap.org/export/embed.html",response.data)
            self.assertIn(b"job_id=1",response.data)

    def test_unknown_city_no_frame(self):
        with patch("website.views.mysql") as db:
            db.connection.cursor.return_value.fetchall.return_value = [dict(jobID=1,jobtitle="Remote role",city="Unknown",accommodation_codes=None)]
            response=self.client.get("/accessibility_map?map=1")
            self.assertIn(b"Remote role",response.data)
            self.assertNotIn(b"<iframe",response.data)

    def test_exact_listing_and_invalid_id(self):
        with patch("website.views.mysql") as db:
            cursor=db.connection.cursor.return_value
            cursor.fetchall.return_value=[]
            self.assertEqual(self.client.get("/jobs?job_id=7").status_code,200)
            self.assertIn("jobID = %s",cursor.execute.call_args.args[0])
            self.assertEqual(cursor.execute.call_args.args[1],[7])
            self.assertEqual(self.client.get("/jobs?job_id=bad").status_code,200)
            self.assertEqual(cursor.execute.call_args.args[1],[0])

    def test_legacy_routes(self):
        self.assertEqual(self.client.get("/accessibility_map_v2").status_code,302)
        self.assertEqual(self.client.get("/test_accessibility_map").status_code,302)
        self.assertEqual(self.client.get("/api/accessible_locations").status_code,410)
        with patch("website.views.mysql") as db:
            db.connection.cursor.return_value.fetchall.return_value=[("Irbid",)]
            self.assertEqual(self.client.get("/api/cities").json,{"cities":["Irbid"]})
            sql=db.connection.cursor.return_value.execute.call_args.args[0]
            self.assertIn("FROM job WHERE status = 'Open'",sql)
