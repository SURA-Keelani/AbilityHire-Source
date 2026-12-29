"""Deterministic warm-up and public-job cache tests (no model downloads)."""
import unittest
from unittest.mock import patch
import hashlib

import numpy as np
from website import semantic_matching as semantic


class StubEncoder:
    def __init__(self):
        self.calls = []

    def encode(self, texts, **kwargs):
        self.calls.append(list(texts))
        return np.asarray([[1., 0.] if "python" in text.lower() else [0., 1.]
                           for text in texts])


class SemanticOptimizationTests(unittest.TestCase):
    def setUp(self):
        self.encoder = StubEncoder()
        self.cache = semantic.JobEmbeddingCache(limit=8, ttl=300)
        self.model_patch = patch.object(semantic, "_local_model", return_value=self.encoder)
        self.cache_patch = patch.object(semantic, "_JOB_CACHE", self.cache)
        self.model_patch.start()
        self.cache_patch.start()
        self.addCleanup(self.model_patch.stop)
        self.addCleanup(self.cache_patch.stop)
        self.jobs = [{"jobtitle": "Python role", "jobdescription": "Data"},
                     {"jobtitle": "Other role", "jobdescription": "Support"}]

    def test_warmup_validates_only_fictional_text(self):
        self.assertEqual(semantic.warm_semantic_model(), 2)
        self.assertEqual(self.encoder.calls, [["data analysis", "تحليل البيانات"]])
        self.assertEqual(len(self.cache.entries), 0)

    def test_warmup_failure_returns_review(self):
        with patch.object(semantic, "_local_model", side_effect=OSError):
            self.assertFalse(semantic.report_semantic_warmup())

    def test_cache_reuses_job_chunks_not_profile_and_preserves_ranking(self):
        baseline = semantic.rank_semantically(["Python"], self.jobs, encoder=StubEncoder())
        first = semantic.rank_semantically(["Python"], self.jobs, cache_jobs=True)
        second = semantic.rank_semantically(["Python"], self.jobs, cache_jobs=True)
        self.assertEqual(baseline, first)
        self.assertEqual(first, second)
        self.assertEqual(self.encoder.calls[-1], ["Python"])
        semantic.rank_semantically(["private fixture skill"], self.jobs, cache_jobs=True)
        self.assertEqual(self.encoder.calls[-1], ["private fixture skill"])
        self.assertNotIn(hashlib.sha256(b"private fixture skill").digest(), self.cache.entries)
        self.assertTrue(all(isinstance(key, bytes) and len(key) == 32 for key in self.cache.entries))

    def test_changed_content_misses_and_removed_jobs_not_returned(self):
        semantic.rank_semantically(["Python"], self.jobs, cache_jobs=True)
        updated = [{"jobtitle": "Python role", "jobdescription": "New description"}]
        ranked = semantic.rank_semantically(["Python"], updated, cache_jobs=True)
        self.assertEqual(self.encoder.calls[-1], ["Python", "New description"])
        self.assertEqual([result.job for result in ranked], updated)

    def test_injected_encoder_does_not_access_shared_cache(self):
        semantic.rank_semantically(["Python"], self.jobs, encoder=StubEncoder(), cache_jobs=True)
        self.assertEqual(len(self.cache.entries), 0)
        self.assertEqual(self.encoder.calls, [])

    def test_cache_is_opt_in(self):
        semantic.rank_semantically(["Python"], self.jobs)
        self.assertEqual(len(self.cache.entries), 0)

    def test_ttl_eviction_and_model_identity(self):
        cache = semantic.JobEmbeddingCache(limit=1, ttl=5)
        cache.prepare(self.encoder, 0)
        cache.put(b"a", np.asarray([1., 0.]), 0)
        cache.put(b"b", np.asarray([0., 1.]), 1)
        self.assertIsNone(cache.get(b"a"))
        self.assertIsNotNone(cache.get(b"b"))
        cache.prepare(self.encoder, 6)
        self.assertIsNone(cache.get(b"b"))
        cache.put(b"c", np.asarray([1., 0.]), 6)
        cache.prepare(StubEncoder(), 7)
        self.assertEqual(len(cache.entries), 0)

    def test_cache_vectors_copied_and_size_bounded(self):
        vector = np.asarray([1., 0.])
        self.cache.put(b"a", vector, 0)
        vector[0] = 0.
        self.assertEqual(self.cache.get(b"a")[0], 1.)
        self.assertFalse(self.cache.get(b"a").flags.writeable)
        self.cache.put(b"large", np.ones(1000), 0)
        self.assertIsNone(self.cache.get(b"large"))

    def test_invalid_vectors_never_cached(self):
        with patch.object(self.encoder, "encode", return_value=np.zeros((5, 2))):
            with self.assertRaises(semantic.SemanticUnavailable):
                semantic.rank_semantically(["Python"], self.jobs, cache_jobs=True)
        self.assertEqual(len(self.cache.entries), 0)
