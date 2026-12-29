import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import release_readiness as readiness


class ReleaseReadinessTests(unittest.TestCase):
    def test_candidate_identifier(self):
        for label in ("0.1.0-rc.1", "v1.2.3-rc.2"):
            self.assertTrue(readiness.valid_candidate(label))
        for label in ("1.0.0", "latest", "01.0.0-rc.1", "0.1.0-rc.0", "a/b"):
            self.assertFalse(readiness.valid_candidate(label))

    def test_required_versions_and_includes(self):
        files = {
            "requirements-release.txt": b"-r requirements-deploy.txt\n-r requirements-semantic.txt\n-r requirements-cv.txt\n",
            "requirements-deploy.txt": b"-r requirements.txt\nwaitress>=3,<4\n",
            "requirements.txt": b"Flask>=3,<4\n",
            "requirements-semantic.txt": b"sentence-transformers>=3,<6\n",
            "requirements-cv.txt": b"pypdf>=6,<8\n",
        }
        versions = {"flask":"3.1.0", "waitress":"3.0.2", "sentence-transformers":"5.0.0", "pypdf":"6.21"}
        self.assertEqual(readiness.release_packages(files, versions.__getitem__), versions)
        with self.assertRaises(ValueError):
            readiness.release_packages(files, lambda _: "0.1")
        files["requirements-release.txt"] += b"-r requirements-vector.txt\n"
        with self.assertRaises(ValueError):
            readiness.release_packages(files, versions.__getitem__)

    def test_dirty_or_untracked_secret_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with patch("release_readiness.git", side_effect=[str(root).encode(), b" M file"]):
                with self.assertRaises(ValueError):
                    readiness.tracked_inputs(root)
            paths = "\0".join(sorted(readiness.INPUTS | {".env"})).encode()
            with patch("release_readiness.git", side_effect=[str(root).encode(), b"", b"a"*40, paths]):
                with self.assertRaises(ValueError):
                    readiness.tracked_inputs(root)

    def test_report_never_grants_production_approval(self):
        with patch("release_readiness.tracked_inputs", return_value=("a"*40, {"input":b"abc"})), \
             patch("release_readiness.release_packages", return_value={"flask":"3.1.0"}), \
             patch("release_readiness.command"), patch("release_readiness.validate_release_dependencies"):
            report = readiness.candidate_report("0.1.0-rc.1")
        self.assertFalse(report["production_approved"])
        self.assertEqual(len(report["pending_production_gates"]), 8)
        self.assertEqual(report["committed_input_sha256"]["input"],
                         "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        self.assertNotIn("SECRET_KEY", str(report))
        self.assertNotIn("MYSQL_PASSWORD", str(report))
