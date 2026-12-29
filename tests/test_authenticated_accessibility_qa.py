import unittest

from authenticated_accessibility_qa import permits, ROLE_PAGES, fixture_check


class AuthenticatedQAGuards(unittest.TestCase):
    def test_allowlisted_role_pages_read_only(self):
        for pages in ROLE_PAGES.values():
            for page in pages:
                self.assertTrue(permits("GET", page))
                self.assertFalse(permits("POST", page))

    def test_mutations_not_allowed(self):
        for page in ("/apply_job", "/delete_job", "/admin/moderate/1", "/notifications/mark_all_read",
                     "/edit_job/2", "/job-matching/cv", "/logout", "/signup"):
            self.assertFalse(permits("POST", page))
        self.assertFalse(permits("GET", "/edit_job/2"))
        self.assertFalse(permits("GET", "/api/cities"))

    def test_fixture_check_refuses_unexpected_accounts(self):
        class Unknown:
            def execute(self, query):
                pass
            def fetchall(self):
                return ((5, "someone@example.invalid"),)
        with self.assertRaises(RuntimeError):
            fixture_check(Unknown())


if __name__ == "__main__":
    unittest.main()
