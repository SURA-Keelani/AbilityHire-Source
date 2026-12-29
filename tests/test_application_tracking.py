import unittest
from unittest.mock import MagicMock
from website.application_tracking import allowed_transition, record_status, positive_id


class TrackingTests(unittest.TestCase):
    def test_manual_transitions(self):
        self.assertTrue(allowed_transition("applied","under_review"))
        self.assertTrue(allowed_transition("under_review","shortlisted"))
        self.assertTrue(allowed_transition("shortlisted","interview"))
        self.assertTrue(allowed_transition("interview","accepted"))
        self.assertTrue(allowed_transition("applied","rejected"))
        self.assertFalse(allowed_transition("applied","accepted"))
        self.assertFalse(allowed_transition("accepted","under_review"))
        self.assertFalse(allowed_transition("under_review","under_review"))

    def test_status_event_after_ownership_and_application_check(self):
        cur=MagicMock()
        cur.fetchone.side_effect=[(14,),(1,),None]
        self.assertEqual(record_status(cur,7,3,14,"under_review"),"updated")
        calls=cur.execute.call_args_list
        self.assertIn("publisherID=%s FOR UPDATE",calls[0].args[0])
        self.assertEqual(calls[0].args[1],(14,7))
        self.assertIn("FROM applyto",calls[1].args[0])
        self.assertEqual(calls[-1].args[1],(3,14,"under_review"))
        self.assertIn("INSERT INTO application_status_events",calls[-1].args[0])

    def test_owner_mismatch_no_insert(self):
        cur=MagicMock()
        cur.fetchone.return_value=None
        self.assertEqual(record_status(cur,7,3,14,"under_review"),"not_found")
        self.assertEqual(cur.execute.call_count,1)

    def test_nonapplicant_no_insert(self):
        cur=MagicMock()
        cur.fetchone.side_effect=[(14,),None]
        self.assertEqual(record_status(cur,7,3,14,"under_review"),"not_found")
        self.assertEqual(cur.execute.call_count,2)

    def test_invalid_or_duplicate_transition_no_insert(self):
        cur=MagicMock()
        cur.fetchone.side_effect=[(14,),(1,),("interview",)]
        self.assertEqual(record_status(cur,7,3,14,"interview"),"invalid")
        self.assertEqual(cur.execute.call_count,3)

    def test_id_validation(self):
        self.assertEqual(positive_id("14"),14)
        for invalid in ("x","-1","0",None,"9999999999999"):
            with self.assertRaises(ValueError):
                positive_id(invalid)


if __name__ == "__main__":
    unittest.main()
