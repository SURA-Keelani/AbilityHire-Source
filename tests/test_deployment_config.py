import unittest
from unittest.mock import patch
from importlib.metadata import PackageNotFoundError
from deployment_config import deployment_settings, validate_release_dependencies


class DeploymentConfigTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "SECRET_KEY": "test-only-0123456789-ABCDEFGHIJKLM",
            "MYSQL_USER": "abilityhire", "MYSQL_PASSWORD": "fake-test-password",
            "ABILITYHIRE_ENV": "production",
            "PUBLIC_BASE_URL": "https://jobs.example.org",
        }

    def test_local_default(self):
        config = deployment_settings({})
        self.assertEqual(config["ABILITYHIRE_ENV"], "local")
        self.assertTrue(config["VECTOR_MATCHING_ENABLED"])

    def test_production_forces_secure_cookie_and_host(self):
        self.env["SESSION_COOKIE_SECURE"] = "false"
        config = deployment_settings(self.env)
        self.assertTrue(config["SESSION_COOKIE_SECURE"])
        self.assertFalse(config["VECTOR_MATCHING_ENABLED"])
        self.assertEqual(config["ABILITYHIRE_PROFILE"], "release")
        self.assertEqual(config["TRUSTED_HOSTS"], ["jobs.example.org"])
        self.assertEqual(config["PUBLIC_BASE_URL"], "https://jobs.example.org")

    def test_rejects_weak_or_missing_credentials(self):
        for key, value in [("SECRET_KEY", ""), ("SECRET_KEY", "a"*64),
                           ("MYSQL_USER", "ROOT"), ("MYSQL_PASSWORD", "")]:
            with self.subTest(key=key, value=value):
                with self.assertRaises(ValueError):
                    deployment_settings(dict(self.env, **{key: value}))

    def test_rejects_unsafe_origins(self):
        for origin in ("http://jobs.example.org", "https://user@jobs.example.org",
                       "https://jobs.example.org/path", "https://jobs.example.org?x=1",
                       "https://jobs.example.org:8443", "https://localhost",
                       "https://jobs.example.org/#fragment"):
            with self.subTest(origin=origin):
                with self.assertRaises(ValueError):
                    deployment_settings(dict(self.env, PUBLIC_BASE_URL=origin))

    def test_check_requires_credentials_in_local_mode(self):
        with self.assertRaises(ValueError):
            deployment_settings({}, require_credentials=True)

    def test_unknown_mode_fails_closed(self):
        with self.assertRaises(ValueError):
            deployment_settings({"ABILITYHIRE_ENV": "prodution"})

    def test_release_profile_in_local_rehearsal(self):
        config = deployment_settings({"ABILITYHIRE_PROFILE": "release"})
        self.assertFalse(config["VECTOR_MATCHING_ENABLED"])
        self.assertEqual(config["ABILITYHIRE_ENV"], "local")

    def test_unknown_profile_fails_closed(self):
        with self.assertRaises(ValueError):
            deployment_settings({"ABILITYHIRE_PROFILE": "relese"})

    def test_release_gate_rejects_both_packages(self):
        settings = deployment_settings({"ABILITYHIRE_PROFILE": "release"})
        with patch("deployment_config.version", return_value="1.0"):
            with self.assertRaisesRegex(ValueError, "chromadb, orjson"):
                validate_release_dependencies(settings)

    def test_release_gate_accepts_absent_packages(self):
        settings = deployment_settings({"ABILITYHIRE_PROFILE": "release"})
        with patch("deployment_config.version", side_effect=PackageNotFoundError):
            validate_release_dependencies(settings)

    def test_development_gate_preserves_local_features(self):
        with patch("deployment_config.version") as lookup:
            validate_release_dependencies(deployment_settings({}))
        lookup.assert_not_called()
