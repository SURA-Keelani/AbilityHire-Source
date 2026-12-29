import unittest
from website.employer_dashboard import summarize_pipeline, applicant_filters, filter_applicants


class EmployerDashboardTests(unittest.TestCase):
    def test_pipeline_counts_and_zeros(self):
        result=summarize_pipeline([
            {"application_status":"under_review","total":3},
            {"application_status":"applied","total":2},
            {"application_status":"accepted","total":1},
        ])
        self.assertEqual(result["application_count"],6)
        self.assertEqual(result["new_count"],2)
        self.assertEqual(result["review_count"],5)
        self.assertEqual(len(result["pipeline"]),6)
        self.assertEqual(dict((x["status"],x["count"]) for x in result["pipeline"])["interview"],0)

    def test_empty_pipeline(self):
        result=summarize_pipeline([])
        self.assertEqual(result["application_count"],0)
        self.assertTrue(all(x["count"]==0 for x in result["pipeline"]))

    def test_validate_and_bind_filters(self):
        selected=applicant_filters("14","under_review")
        self.assertEqual(selected,(14,"under_review"))
        sql,params=filter_applicants(*selected)
        self.assertEqual(sql.count("%s"),2)
        self.assertEqual(params,[14,"under_review"])
        self.assertNotIn("under_review",sql)

    def test_unknown_filters_ignored(self):
        self.assertEqual(applicant_filters("invalid","bad"),(None,""))
        self.assertEqual(filter_applicants(None,""),("",[]))


if __name__ == "__main__":
    unittest.main()
