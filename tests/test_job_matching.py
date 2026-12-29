import unittest

from website.job_matching import parse_skills, rank_jobs, tokenize, contains_phrase
from website.matching_demo import DEMO_JOBS


class JobMatchingTests(unittest.TestCase):
    def test_parsing_and_alias_deduplication(self):
        self.assertEqual(parse_skills("Python، بايثون; SQL\nSQL"), ["Python", "SQL"])

    def test_ml_profile_ranks_ml_role_first(self):
        skills = parse_skills("Python, TensorFlow, scikit-learn, machine learning")
        ranked = rank_jobs(skills, DEMO_JOBS)
        self.assertEqual(ranked[0].job["jobID"], "demo-1")
        self.assertEqual(set(ranked[0].matched_skills), set(skills))
        self.assertTrue(all(a.score >= b.score for a, b in zip(ranked, ranked[1:])))
        self.assertTrue(all(0 < item.score <= 100 for item in ranked))

    def test_sql_profile_ranks_data_role(self):
        results = rank_jobs(parse_skills("SQL, PostgreSQL, ETL, data pipelines"), DEMO_JOBS)
        self.assertEqual(results[0].job["jobID"], "demo-2")

    def test_arabic_aliases(self):
        ranked = rank_jobs(parse_skills("بايثون، تعلم الآلة، TensorFlow"), DEMO_JOBS)
        self.assertEqual(ranked[0].job["jobID"], "demo-1")
        self.assertIn("تعلم الآلة", ranked[0].matched_skills)

    def test_technical_token_boundaries(self):
        self.assertTrue(contains_phrase(tokenize("C++ and C#"), tokenize("C++")))
        self.assertFalse(contains_phrase(tokenize("JavaScript developer"), tokenize("Java")))

    def test_no_overlap_and_empty_input(self):
        self.assertEqual(rank_jobs(["Fortran"], DEMO_JOBS), [])
        self.assertEqual(rank_jobs([], DEMO_JOBS), [])
        self.assertEqual(rank_jobs(["Python"], []), [])

    def test_limits_and_invalid_input(self):
        with self.assertRaises(ValueError):
            parse_skills("x" * 1501)
        with self.assertRaises(ValueError):
            parse_skills("x" * 81)
        with self.assertRaises(ValueError):
            parse_skills(",".join(f"skill{i}" for i in range(25)))

    def test_disability_and_other_personal_fields_do_not_affect_scores(self):
        skills = ["Python", "SQL"]
        jobs = [{"jobID": 1, "jobtitle": "Analyst", "jobdescription": "Python SQL"}]
        base = rank_jobs(skills, jobs)[0].score
        altered = [{**jobs[0], "disability_type": "irrelevant", "gender": "irrelevant"}]
        self.assertEqual(base, rank_jobs(skills, altered)[0].score)

    def test_identical_inputs_are_deterministic(self):
        skills = ["Python", "SQL"]
        first = [(r.job["jobID"], r.score) for r in rank_jobs(skills, DEMO_JOBS)]
        second = [(r.job["jobID"], r.score) for r in rank_jobs(skills, DEMO_JOBS)]
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
