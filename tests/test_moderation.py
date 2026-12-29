import unittest
from website.moderation import REASON_CODES, normalize_username, public_visibility, hidden_flag, token_matches, digest_token
class ModerationTests(unittest.TestCase):
    def test_visibility_scoped(self):
        self.assertIn("m.jobID=job.jobID", public_visibility())
        self.assertIn("m.jobID=j.jobID", public_visibility("j"))
        self.assertIn("m.is_hidden=1", public_visibility())
        self.assertIn("AS is_hidden", hidden_flag())
        with self.assertRaises(ValueError): public_visibility("j; DELETE")
    def test_token_validation(self):
        self.assertTrue(token_matches("token","token"))
        for token in (None,"","wrong","توكن","a"*129):
            self.assertFalse(token_matches("token",token))
        self.assertEqual(len(digest_token("test")),64)
    def test_username_and_reason_validation(self):
        self.assertEqual(normalize_username(" Sura.Admin "),"sura.admin")
        for value in ("", "ab", "a b", "أدمن", "abc"*20):
            with self.assertRaises(ValueError): normalize_username(value)
        self.assertIn("accessibility", REASON_CODES)
        self.assertNotIn("arbitrary", REASON_CODES)
