import json
import unittest
from pathlib import Path
from unittest.mock import patch

import staging_qa
import staging_audit


class StagingTests(unittest.TestCase):
    def test_fixed_isolated_production_settings(self):
        from deployment_config import deployment_settings
        env=staging_qa.isolated_environment("qa-only")
        settings=deployment_settings(env,require_credentials=True)
        self.assertEqual(env["MYSQL_DB"],"abilityhireqa")
        self.assertEqual(env["MYSQL_USER"],"abilityhireqa")
        self.assertEqual(settings["PUBLIC_BASE_URL"],"https://abilityhire.test")
        self.assertTrue(settings["SESSION_COOKIE_SECURE"])
        self.assertFalse(settings["VECTOR_MATCHING_ENABLED"])
        self.assertEqual(env["GMAIL_PASSWORD"],"")
        self.assertEqual(env["PYTHON_DOTENV_DISABLED"],"1")

    def test_read_only_guard(self):
        for route in ("/jobs","/health/ready","/job-matching"):
            self.assertTrue(staging_qa.permits("GET",route))
        self.assertTrue(staging_qa.permits("POST","/job-matching","demo","lexical"))
        for route in ("/logout","/login","/signup","/apply_job","/delete_job","/job-matching/cv"):
            self.assertFalse(staging_qa.permits("POST",route))
        self.assertFalse(staging_qa.permits("POST","/job-matching","live","lexical"))
        self.assertFalse(staging_qa.permits("POST","/job-matching","demo","semantic"))

    def test_cookie_and_token_parser(self):
        good={"set-cookie":"session=synthetic; Secure; HttpOnly; SameSite=Lax"}
        self.assertEqual(staging_audit.secure_session(good),"session=synthetic")
        with self.assertRaises(ValueError):
            staging_audit.secure_session({"set-cookie":"session=synthetic; HttpOnly; SameSite=Lax"})
        parser=staging_audit.TokenParser(b'<input name="form_csrf" value="sample">')
        self.assertEqual(parser.tokens,["sample"])

    def test_audit_contract_mocked(self):
        marker=json.dumps({"status":"qa-staging-v1","schema":"abilityhireqa",
                           "proxy_ok":True,"release":True,"vector_enabled":False}).encode()
        valid_headers={"set-cookie":"session=sample; Secure; HttpOnly; SameSite=Lax",
                       "strict-transport-security":"max-age=31536000",
                       "content-security-policy":"frame-ancestors 'none'",
                       "cache-control":"no-store","x-request-id":"a"*32}
        responses=[(200,{},marker),(308,{"location":"https://abilityhire.test/health/live"},b""),
                   (400,{},b""),(421,{},b""),(200,{},marker),(200,{},b'{"status":"ok"}'),
                   (200,{},b'{"status":"ready"}'),
                   (200,valid_headers,b'<select name="method"></select><input name="form_csrf" value="sample">'),
                   (403,{},b""),(403,{},b""),(200,{},b"Fictional examples Keyword matching"),
                   (503,{},b"")]
        with patch("staging_audit.ssl.create_default_context"), patch("staging_audit.request",side_effect=responses):
            self.assertTrue(staging_audit.run(Path("fake-ca.crt")))
        responses[-1]=(200,{},b"")
        with patch("staging_audit.ssl.create_default_context"), patch("staging_audit.request",side_effect=responses):
            self.assertFalse(staging_audit.run(Path("fake-ca.crt")))


if __name__=="__main__":
    unittest.main()
