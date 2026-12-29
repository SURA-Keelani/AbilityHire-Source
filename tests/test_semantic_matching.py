"""Deterministic scoring tests; real model smoke test is a separate setup step."""
import unittest
from unittest.mock import patch

import numpy as np
from website.semantic_matching import rank_semantically, SemanticUnavailable, _job_chunks


class StubEncoder:
    def encode(self, texts, **kwargs):
        return np.asarray([
            [1., 0.] if any(word in text.lower() for word in ("python", "software", "برمجة"))
            else [0., 1.] for text in texts
        ])


class SemanticTests(unittest.TestCase):
    def test_related_meaning_without_exact_phrase(self):
        jobs = [
            {"jobtitle": "Customer support", "jobdescription": "CRM"},
            {"jobtitle": "Software developer", "jobdescription": "Build applications"},
        ]
        ranked = rank_semantically(["Python"], jobs, encoder=StubEncoder())
        self.assertEqual(len(ranked), 1)
        self.assertEqual(ranked[0].job, jobs[1])
        self.assertEqual(ranked[0].matched_skills, ())
        self.assertEqual(ranked[0].not_mentioned, ("Python",))
        self.assertEqual(ranked[0].score, 70)

    def test_explicit_match_adds_coverage(self):
        job = {"jobtitle": "Software developer", "jobdescription": "Python"}
        result = rank_semantically(["Python"], [job], encoder=StubEncoder())[0]
        self.assertEqual(result.score, 100)
        self.assertEqual(result.matched_skills, ("Python",))

    def test_empty_does_not_load_model(self):
        with patch("website.semantic_matching._local_model") as model:
            self.assertEqual(rank_semantically(["Python"], []), [])
            model.assert_not_called()

    def test_missing_model_is_reported(self):
        with patch("website.semantic_matching._local_model", side_effect=OSError):
            with self.assertRaises(SemanticUnavailable):
                rank_semantically(["Python"], [{"jobtitle": "Developer"}])

    def test_chunk_limit(self):
        self.assertLessEqual(len(_job_chunks({"jobtitle": "Role", "jobdescription": "word " * 5000})), 5)

    def test_invalid_vectors_are_rejected(self):
        class Invalid:
            def encode(self, texts, **kwargs):
                return np.zeros((len(texts), 2))
        with self.assertRaises(SemanticUnavailable):
            rank_semantically(["Python"], [{"jobtitle": "Developer"}], encoder=Invalid())


if __name__ == "__main__":
    unittest.main()
