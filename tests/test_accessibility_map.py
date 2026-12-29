import unittest
from urllib.parse import urlparse, parse_qs
from website.accessibility_map import city_info, group_jobs

class AccessibilityMapTests(unittest.TestCase):
    def test_city_aliases_and_coordinates(self):
        for label in ("  IRBID ", "إربد", "اربد"):
            info = city_info(label)
            self.assertEqual(info["key"], "irbid")
            params = parse_qs(urlparse(info["embed"]).query)
            self.assertEqual(params["marker"], ["32.556,35.850"])
            self.assertEqual(urlparse(info["embed"]).netloc, "www.openstreetmap.org")

    def test_unknown_city_not_guessed(self):
        for raw in ("Remote", "Unlisted City", "", "<script>alert(1)</script>"):
            result = city_info(raw)
            self.assertFalse(result["mapped"])
            self.assertIsNone(result["embed"])
            self.assertIsNone(result["external"])

    def test_grouping_and_public_fields(self):
        rows = [
            dict(jobID=1, jobtitle="ML", city="irbid", accommodation_codes="remote", address="secret", seekerID=9),
            dict(jobID=2, jobtitle="Data", city="إربد", accommodation_codes="flexible_hours"),
            dict(jobID=3, jobtitle="Other", city="Unknown", accommodation_codes=None)
        ]
        groups = group_jobs(rows)
        self.assertEqual([len(g["jobs"]) for g in groups], [2, 1])
        self.assertNotIn("address", groups[0]["jobs"][0])
        self.assertNotIn("seekerID", groups[0]["jobs"][0])

if __name__ == "__main__":
    unittest.main()
