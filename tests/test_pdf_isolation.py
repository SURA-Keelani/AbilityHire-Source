"""Exercise the real worker, failure cleanup and bounded reply protocol."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from website import cv_isolation as isolation
from website.cv_skills import CVError, extract_cv_skills
from test_cv_skills import sample_pdf


def reply(value):
    return json.dumps(value).encode("utf-8")


class ProtocolTests(unittest.TestCase):
    def test_only_canonical_ordered_skills_returned(self):
        result = isolation.decode_reply(reply({"ok": True, "skills": ["Python", "SQL"], "truncated": False}))
        self.assertEqual(result.skills, ("Python", "SQL"))
        for fields in (["private@example.invalid"], ["SQL", "Python"], ["Python", "Python"], [123]):
            with self.subTest(fields=fields), self.assertRaisesRegex(CVError, "worker_failed"):
                isolation.decode_reply(reply({"ok": True, "skills": fields, "truncated": False}))

    def test_unrecognized_fields_errors_and_overflow_rejected(self):
        for payload in (b"x" * (isolation.MAX_REPLY + 1), b"not json",
                        reply({"ok": False, "code": "private name"}),
                        reply({"ok": True, "skills": ["Python"], "truncated": 0}),
                        reply({"ok": True, "skills": ["Python"], "truncated": False, "raw": "leak"})):
            with self.subTest(payload=payload[:30]), self.assertRaisesRegex(CVError, "worker_failed"):
                isolation.decode_reply(payload)

    def test_expected_error_code_preserved(self):
        with self.assertRaisesRegex(CVError, "encrypted"):
            isolation.decode_reply(reply({"ok": False, "code": "encrypted"}))

    def test_only_operating_system_env_inherited(self):
        with patch.dict(os.environ, {"MYSQL_PASSWORD": "not-for-worker",
                                     "SECRET_KEY": "test-only", "HF_TOKEN": "test-only",
                                     "GMAIL_PASSWORD": "test-only"}):
            env = isolation.worker_environment()
        self.assertFalse(set(env) & {"MYSQL_PASSWORD", "SECRET_KEY", "HF_TOKEN", "GMAIL_PASSWORD"})

    def test_worker_uses_isolated_interpreter_and_no_site_hooks(self):
        command = isolation.worker_command()
        self.assertIn("-I", command)
        self.assertIn("-S", command)
        self.assertIn(str(isolation.WORKER_PATH), command)
        if os.name == "nt":
            self.assertEqual(command[0], os.sys._base_executable)

    def test_busy_rejected_before_process_spawn(self):
        self.assertTrue(isolation._SLOTS.acquire(blocking=False))
        try:
            with patch.object(isolation.subprocess, "Popen") as spawn:
                with self.assertRaisesRegex(CVError, "busy"):
                    extract_cv_skills(b"%PDF-fictional")
                spawn.assert_not_called()
        finally:
            isolation._SLOTS.release()


@unittest.skipUnless(os.name == "nt" or os.sys.platform.startswith("linux"),
                     "resource limits supported on Windows and Linux")
class RealWorkerTests(unittest.TestCase):
    def test_timeout_kills_worker_and_releases_slot(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = Path(folder) / "sleep_worker.py"
            worker.write_text("import sys,time\nsys.stdin.buffer.read()\ntime.sleep(10)\n", encoding="utf-8")
            with patch.object(isolation, "WORKER_PATH", worker), patch.object(isolation, "WALL_SECONDS", 1):
                with self.assertRaisesRegex(CVError, "timeout"):
                    extract_cv_skills(b"%PDF-fictional")
        self.assertTrue(isolation._SLOTS.acquire(blocking=False))
        isolation._SLOTS.release()

    def test_crash_does_not_reuse_worker_or_slot(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = Path(folder) / "crash_worker.py"
            worker.write_text("import sys\nsys.stdin.buffer.read()\nsys.exit(9)\n", encoding="utf-8")
            with patch.object(isolation, "WORKER_PATH", worker):
                with self.assertRaisesRegex(CVError, "worker_failed"):
                    extract_cv_skills(b"%PDF-fictional")
        self.assertTrue(isolation._SLOTS.acquire(blocking=False))
        isolation._SLOTS.release()

    def test_oversized_reply_is_bounded(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = Path(folder) / "overflow_worker.py"
            worker.write_text("import sys\nsys.stdin.buffer.read()\nsys.stdout.buffer.write(b'x'*100000)\n",
                              encoding="utf-8")
            with patch.object(isolation, "WORKER_PATH", worker):
                with self.assertRaisesRegex(CVError, "worker_failed"):
                    extract_cv_skills(b"%PDF-fictional")

    @unittest.skipUnless(importlib.util.find_spec("pypdf"), "pypdf not installed")
    def test_real_pdf_then_bad_then_real_pdf(self):
        pdf = sample_pdf(text="FictionalPrivateMarker Python SQL")
        self.assertEqual(extract_cv_skills(pdf).skills, ("Python", "SQL"))
        with self.assertRaisesRegex(CVError, "unreadable"):
            extract_cv_skills(b"%PDF-1.4\ninvalid")
        self.assertEqual(extract_cv_skills(pdf).skills, ("Python", "SQL"))


if __name__ == "__main__":
    unittest.main()
