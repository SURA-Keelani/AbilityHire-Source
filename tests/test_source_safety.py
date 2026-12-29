"""Dependency-free checks for the development snapshot; not end-to-end tests."""
import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class SourceSafetyTests(unittest.TestCase):
    def read(self, path):
        return (ROOT / path).read_text(encoding="utf-8")

    def test_python_sources_parse(self):
        for path in [ROOT / "main.py", *sorted((ROOT / "website").glob("*.py"))]:
            with self.subTest(path=path.name):
                ast.parse(path.read_text(encoding="utf-8"))

    def test_config_uses_environment(self):
        source = self.read("website/__init__.py")
        for name in ("SECRET_KEY", "MYSQL_PASSWORD", "GOOGLE_MAPS_API_KEY"):
            self.assertIn(f'os.getenv("{name}"', source)
        self.assertIn("debug=False", self.read("main.py"))

    def test_new_passwords_are_hashed(self):
        source = self.read("website/auth.py")
        self.assertIn("generate_password_hash(password)", source)
        self.assertIn("check_password_hash(seeker_password, password)", source)
        self.assertIn("check_password_hash(publisher_password, password)", source)
        self.assertNotIn("seeker_password == password", source)
        self.assertNotIn("publisher_password == password", source)

    def test_schema_contains_no_user_data(self):
        sql = self.read("Database/schema.sql")
        self.assertNotIn("INSERT INTO", sql.upper())
        for table in ("jobseeker", "jobpublisher", "job", "applyto", "favorites",
                      "notifications", "user_settings", "accessible_locations"):
            self.assertIn("CREATE TABLE \"" + table, sql.replace(chr(96), '"'))


if __name__ == "__main__":
    unittest.main()
