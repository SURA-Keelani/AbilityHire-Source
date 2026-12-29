"""Vector indexing tests with deterministic embeddings and optional real Chroma."""
import importlib.util
import unittest
import uuid

import numpy as np
from website.vector_matching import rank_with_vectors, VectorUnavailable


class StubEncoder:
    def __init__(self):
        self.calls = []

    def encode(self, texts, **kwargs):
        self.calls.append(list(texts))
        return np.asarray([[1., 0.] if any(word in text.lower() for word in
                           ("python", "software", "programming")) else [0., 1.]
                           for text in texts])


class MemoryCollection:
    def __init__(self):
        self.data = {}

    def get(self, ids=None, include=None):
        ids = list(self.data) if ids is None else [key for key in ids if key in self.data]
        return {"ids": ids, "embeddings": [self.data[key] for key in ids]}

    def delete(self, ids):
        for key in ids:
            del self.data[key]

    def upsert(self, ids, embeddings):
        self.data.update(zip(ids, embeddings))

    def query(self, query_embeddings, n_results, include):
        vectors = np.asarray(list(self.data.values()))
        keys = list(self.data)
        return {"ids": [[keys[i] for i in np.argsort(-(vectors @ q))[:n_results]]
                        for q in query_embeddings]}


JOBS = [
    {"jobID": 1, "jobtitle": "Software developer", "jobdescription": "Programming"},
    {"jobID": 2, "jobtitle": "Customer Support", "jobdescription": "Answer calls"},
]


class VectorMatchingTests(unittest.TestCase):
    def setUp(self):
        self.model = StubEncoder()
        self.index = MemoryCollection()

    def test_retrieval_and_reuse(self):
        results, first = rank_with_vectors(["Python"], JOBS, "demo", collection=self.index, encoder=self.model)
        self.assertEqual(results[0].job["jobID"], 1)
        self.assertEqual(results[0].score, 70)
        self.assertEqual(first.new_chunks, 4)
        self.assertEqual(first.indexed_chunks, 4)
        self.model.calls.clear()
        _, second = rank_with_vectors(["Python"], JOBS, "demo", collection=self.index, encoder=self.model)
        self.assertEqual(second.new_chunks, 0)
        self.assertEqual(self.model.calls, [["Python"]])
        self.assertEqual(len(self.index.data), 4)

    def test_changed_and_closed_jobs_remove_stale_vectors(self):
        rank_with_vectors(["Python"], JOBS, collection=self.index, encoder=self.model)
        original = set(self.index.data)
        changed = [{**JOBS[0], "jobdescription": "Python"}]
        results, stats = rank_with_vectors(["Python"], changed, collection=self.index, encoder=self.model)
        self.assertEqual(stats.indexed_chunks, 2)
        self.assertEqual(stats.new_chunks, 1)
        self.assertEqual(len(original - set(self.index.data)), 3)
        self.assertEqual(results[0].matched_skills, ("Python",))
        results, stats = rank_with_vectors(["Python"], [], collection=self.index, encoder=self.model)
        self.assertEqual(results, [])
        self.assertEqual(stats.indexed_chunks, 0)
        self.assertEqual(self.index.data, {})

    def test_failure_reported(self):
        class Broken:
            def get(self, **kwargs):
                raise OSError("test")
        with self.assertRaises(VectorUnavailable):
            rank_with_vectors(["Python"], JOBS, collection=Broken(), encoder=self.model)

    @unittest.skipUnless(importlib.util.find_spec("chromadb"), "optional Chroma dependency is not installed")
    def test_real_chroma_ephemeral_retrieval(self):
        import chromadb
        from chromadb.config import Settings
        client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
        collection = client.create_collection(
            name="test-" + uuid.uuid4().hex,
            embedding_function=None, configuration={"hnsw": {"space": "cosine"}},
        )
        try:
            results, stats = rank_with_vectors(["Python"], JOBS, collection=collection, encoder=self.model)
            self.assertEqual(results[0].job["jobID"], 1)
            self.assertEqual(stats.indexed_chunks, 4)
            _, stats = rank_with_vectors(["Python"], JOBS, collection=collection, encoder=self.model)
            self.assertEqual(stats.new_chunks, 0)
        finally:
            client.delete_collection(collection.name)


if __name__ == "__main__":
    unittest.main()
