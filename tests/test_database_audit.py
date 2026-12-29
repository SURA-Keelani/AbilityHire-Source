import unittest
from database_audit import grant_status, index_findings, UNIQUE_KEYS, INDEX_PREFIXES


class GrantTests(unittest.TestCase):
    def test_schema_dml_allowed(self):
        self.assertEqual(grant_status([
            "GRANT USAGE ON *.* TO `demo`@`localhost`",
            "GRANT SELECT, INSERT, UPDATE, DELETE ON `abilityhire`.* TO `demo`@`localhost`",
        ], "abilityhire", "NONE"), "PASS")

    def test_table_dml_allowed(self):
        self.assertEqual(grant_status(["GRANT SELECT ON `abilityhire`.`job` TO demo"],
                                     "abilityhire", "NONE"), "PASS")

    def test_global_ddl_other_schema_and_grant_option_rejected(self):
        for grant in ("GRANT SELECT ON *.* TO demo",
                      "GRANT CREATE ON abilityhire.* TO demo",
                      "GRANT SELECT ON other.* TO demo",
                      "GRANT SELECT ON abilityhire.* TO demo WITH GRANT OPTION",
                      "GRANT ALL PRIVILEGES ON abilityhire.* TO demo"):
            with self.subTest(grant=grant):
                self.assertEqual(grant_status([grant], "abilityhire", "NONE"), "FAIL")

    def test_roles_need_manual_review(self):
        self.assertEqual(grant_status(["GRANT SELECT ON abilityhire.* TO demo"],
                                     "abilityhire", "`reader`@`%`"), "REVIEW")


class IndexTests(unittest.TestCase):
    def test_expected_indexes_pass(self):
        rows = []
        for table, columns in UNIQUE_KEYS.items():
            rows.extend((table, "unique", 0, i, column, None, "YES")
                        for i, column in enumerate(columns, 1))
        for number, (table, columns) in enumerate(INDEX_PREFIXES):
            rows.extend((table, str(number), 1, i, column, None, "YES")
                        for i, column in enumerate(columns, 1))
        self.assertEqual(index_findings(rows), ([], []))

    def test_prefix_and_invisible_index_does_not_prove_uniqueness(self):
        rows = [("jobseeker", "email", 0, 1, "email", 8, "YES"),
                ("jobpublisher", "email", 0, 1, "email", None, "NO")]
        missing, _ = index_findings(rows)
        self.assertIn("jobseeker.email", missing)
        self.assertIn("jobpublisher.email", missing)


class MetadataProbeTests(unittest.TestCase):
    def test_probe_checks_metadata_without_application_row_queries(self):
        from unittest.mock import Mock
        from database_audit import inspect_database, REQUIRED_TABLES, FOREIGN_KEYS
        cursor = Mock()
        cursor.fetchone.side_effect = [
            ("demo@localhost", "abilityhire", "NONE", 1, 1, "STRICT_TRANS_TABLES"),
            ("Ssl_cipher", "TLS_TEST"),
        ]
        indexes = []
        for table, columns in UNIQUE_KEYS.items():
            indexes.extend((table, "unique", 0, i, column, None, "YES")
                           for i, column in enumerate(columns, 1))
        for number, (table, columns) in enumerate(INDEX_PREFIXES):
            indexes.extend((table, str(number), 1, i, column, None, "YES")
                           for i, column in enumerate(columns, 1))
        cursor.fetchall.side_effect = [
            [("GRANT SELECT, INSERT, UPDATE, DELETE ON abilityhire.* TO demo",)],
            [(table, "InnoDB", "utf8mb4_0900_ai_ci") for table in REQUIRED_TABLES],
            indexes, list(FOREIGN_KEYS),
        ]
        results = inspect_database(cursor, "abilityhire", "127.0.0.1")
        self.assertTrue(all(status == "PASS" for status, _, _ in results))
        self.assertEqual(len(results), 12)
        self.assertNotIn("demo@localhost", repr(results))
        self.assertNotIn("TLS_TEST", repr(results))
        statements = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertEqual(len(statements), 6)
        self.assertTrue(all(sql.startswith(("SELECT", "SHOW")) for sql in statements))
        self.assertEqual(sum("INFORMATION_SCHEMA" in sql for sql in statements), 3)
