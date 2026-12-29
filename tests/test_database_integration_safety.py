"""Dependency-free tests for the isolated database rehearsal safety guards."""
import unittest
from pathlib import Path
from database_integration import (ALLOWED, SCHEMAS, CheckFailed,
                                  schema_statements, scoped_grants, REQUIRED_TABLES)


class DatabaseRehearsalGuardTests(unittest.TestCase):
    def setUp(self):
        self.source = (Path(__file__).resolve().parents[1] / "Database/schema.sql").read_text(encoding="utf-8")
        self.grants = ["GRANT USAGE ON *.* TO qa"] + [
            f"GRANT {', '.join(sorted(ALLOWED))} ON `{schema}`.* TO qa"
            for schema in sorted(SCHEMAS)]

    def test_clean_schema_contains_only_table_creation(self):
        statements = schema_statements(self.source)
        self.assertEqual(len(statements), len(REQUIRED_TABLES) + 1)
        self.assertTrue(all(sql.startswith("CREATE TABLE ") for sql in statements))

    def test_extra_schema_switch_or_mutation_rejected(self):
        for injected in ("USE mysql;", "DROP DATABASE abilityhire;",
                         "DELETE FROM job;", "CREATE TABLE unexpected (id INT);",
                         "CREATE TABLE job (id INT REFERENCES abilityhire.job(ID));"):
            with self.subTest(injected=injected), self.assertRaises(CheckFailed):
                schema_statements(self.source + "\n" + injected)

    def test_dedicated_grants_allowed(self):
        self.assertTrue(scoped_grants(self.grants))

    def test_production_global_roles_and_wildcard_grants_rejected(self):
        for grant in ("GRANT SELECT ON abilityhire.* TO qa",
                      "GRANT CREATE ON *.* TO qa",
                      "GRANT SELECT ON abilityhire%.* TO qa",
                      "GRANT `adminrole` TO qa",
                      "GRANT SELECT ON abilityhireqa.* TO qa WITH GRANT OPTION",
                      "GRANT DROP ON abilityhireqa.* TO qa"):
            with self.subTest(grant=grant):
                self.assertFalse(scoped_grants(self.grants + [grant]))

    def test_incomplete_grants_rejected(self):
        self.assertFalse(scoped_grants(self.grants[:-1]))
