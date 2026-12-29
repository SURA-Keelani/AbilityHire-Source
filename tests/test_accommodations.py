"""Tests for structured, employer-reported workplace feature filtering."""
import unittest
from unittest.mock import MagicMock
from website.accommodations import select_features, filter_sql, matches_features, replace_features


class AccommodationTests(unittest.TestCase):
    def test_whitelist_deduplicates(self):
        self.assertEqual(select_features(["flexible_hours","remote","remote"]), ["remote","flexible_hours"])

    def test_unknown_feature_rejected(self):
        with self.assertRaises(ValueError):
            select_features(["not_a_feature"])

    def test_filter_all_preferences_parameterized(self):
        sql, params = filter_sql(["remote","screen_reader"])
        self.assertEqual(sql.count("EXISTS"), 2)
        self.assertEqual(sql.count("%s"), 2)
        self.assertEqual(params, ["remote","screen_reader"])
        self.assertNotIn("screen_reader", sql)

    def test_missing_and_partial_features_do_not_match(self):
        self.assertTrue(matches_features({}, []))
        self.assertFalse(matches_features({}, ["remote"]))
        self.assertFalse(matches_features({"accommodation_codes":"remote"}, ["remote","screen_reader"]))
        self.assertTrue(matches_features({"accommodation_codes":"remote,screen_reader"}, ["remote","screen_reader"]))

    def test_replace_scoped_to_job(self):
        cursor = MagicMock()
        replace_features(cursor, 9, ["screen_reader","remote"])
        self.assertEqual(cursor.execute.call_args.args[1], (9,))
        self.assertEqual(cursor.executemany.call_args.args[1], [(9,"remote"),(9,"screen_reader")])

    def test_invalid_features_never_delete(self):
        cursor = MagicMock()
        with self.assertRaises(ValueError):
            replace_features(cursor, 9, ["invalid"])
        cursor.execute.assert_not_called()


if __name__ == "__main__":
    unittest.main()
