import unittest
from unittest.mock import patch
from html.parser import HTMLParser

from website import create_app


class RelevanceMarkup(HTMLParser):
    """Inspect the actual native score control instead of a removed DIV label."""
    def __init__(self, response):
        super().__init__()
        self.scores = []
        self.invalid_container_labels = []
        self.feed(response.get_data(as_text=True))

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        classes = (values.get("class") or "").split()
        if tag == "progress" and "match-progress" in classes:
            self.scores.append((values.get("aria-label"), values.get("value"), values.get("max")))
        if tag == "div" and "relevance" in classes and ("aria-label" in values or "aria-labelledby" in values):
            self.invalid_container_labels.append(True)


class JobMatchingRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test-only-key"})
        self.client = self.app.test_client()

    def test_guest_can_open_matching(self):
        response = self.client.get("/job-matching")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Find roles that fit", response.data)
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_fictional_demo_is_labeled(self):
        response = self.client.post("/job-matching", data={
            "skills": "Python, TensorFlow, machine learning", "mode": "demo"
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Fictional examples", response.data)
        self.assertIn(b"Machine Learning Engineer", response.data)
        self.assertNotIn(b"View listing", response.data)

    def test_live_matching_reads_open_jobs(self):
        with patch("website.views.mysql") as mock_mysql:
            cursor = mock_mysql.connection.cursor.return_value
            cursor.fetchall.return_value = [{
                "jobID": 42, "jobtitle": "Test data developer",
                "jobdescription": "Python and SQL", "city": "Irbid",
            }]
            response = self.client.post("/job-matching", data={
                "skills": "Python, SQL", "location": "Irbid", "mode": "live"
            })
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"Test data developer", response.data)
            self.assertIn(b"View listing", response.data)
            query, params = cursor.execute.call_args.args
            self.assertIn("status = 'Open'", query)
            self.assertIn("%Irbid%", params)
            self.assertNotIn("disability", query)

    def test_live_empty_results(self):
        with patch("website.views.mysql") as mock_mysql:
            mock_mysql.connection.cursor.return_value.fetchall.return_value = []
            response = self.client.post("/job-matching", data={"skills": "Python", "mode": "live"})
            self.assertIn(b"No matches found", response.data)

    def test_semantic_fallback_is_visible(self):
        with patch("website.semantic_matching._local_model", side_effect=OSError):
            response = self.client.post("/job-matching", data={
                "skills": "Python, SQL", "mode": "demo", "method": "semantic"
            })
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Semantic model unavailable", response.data)
        self.assertIn(b"Keyword matching", response.data)
        markup = RelevanceMarkup(response)
        self.assertTrue(markup.scores, "Expected fallback relevance controls")
        self.assertTrue(all(label == "Text relevance" for label, _, _ in markup.scores))
        self.assertFalse(markup.invalid_container_labels)

    def test_semantic_success_is_labeled(self):
        from website.job_matching import Match
        with patch("website.semantic_matching.rank_semantically", return_value=[
            Match({"jobtitle": "Example role", "city": "Amman", "jobdescription": "Example"}, 65, (), ("Python",))
        ]):
            response = self.client.post("/job-matching", data={
                "skills": "Python", "mode": "demo", "method": "semantic"
            })
        self.assertEqual(response.status_code, 200)
        markup = RelevanceMarkup(response)
        self.assertEqual(markup.scores, [("Semantic relevance", "65", "100")])
        self.assertFalse(markup.invalid_container_labels)
        self.assertNotIn(b"Semantic model unavailable", response.data)

    def test_vector_results_labeled(self):
        from website.vector_matching import VectorStats
        from website.job_matching import Match
        result = Match({"jobtitle": "Example", "city": "Irbid", "jobdescription": "Example"}, 72, (), ("Python",))
        with patch("website.vector_matching.rank_with_vectors", return_value=([result], VectorStats(4, 2, 1))) as retrieve:
            response = self.client.post("/job-matching", data={"skills":"Python", "mode":"demo", "method":"vector"})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"ChromaDB vector search", response.data)
        self.assertIn(b"4 indexed chunks", response.data)
        self.assertEqual(retrieve.call_args.args[2], "demo")

    def test_vector_fallback_labeled(self):
        from website.vector_matching import VectorUnavailable
        with patch("website.vector_matching.rank_with_vectors", side_effect=VectorUnavailable), patch("website.semantic_matching.rank_semantically", return_value=[]):
            response = self.client.post("/job-matching", data={"skills":"Python", "mode":"demo", "method":"vector"})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"ChromaDB unavailable", response.data)

    def test_release_hides_vector_option(self):
        self.app.config["VECTOR_MATCHING_ENABLED"] = False
        response = self.client.get("/job-matching")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b'value="vector"', response.data)
        self.assertIn(b'value="semantic"', response.data)

    def test_release_vector_post_uses_semantic_without_vector_call(self):
        self.app.config["VECTOR_MATCHING_ENABLED"] = False
        with patch("website.vector_matching.rank_with_vectors") as retrieve, patch("website.semantic_matching.rank_semantically", return_value=[]) as semantic:
            response = self.client.post("/job-matching", data={"skills": "Python", "mode": "demo", "method": "vector"})
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"ChromaDB is disabled", response.data)
        self.assertIn(b"Semantic AI", response.data)
        retrieve.assert_not_called()
        semantic.assert_called_once()


    def test_input_validation(self):
        response = self.client.post("/job-matching", data={"skills": "!!!", "mode": "demo"})
        self.assertIn(b"Enter at least one recognizable skill", response.data)


if __name__ == "__main__":
    unittest.main()
