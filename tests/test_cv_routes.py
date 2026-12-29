import unittest
from io import BytesIO
from unittest.mock import patch
from website import create_app
from website.cv_skills import SkillSuggestions, CVError


class CVRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app({"TESTING": True, "SECRET_KEY": "test-only"})
        self.client = self.app.test_client()

    def test_upload_only_suggests_and_does_not_rank(self):
        with patch("website.cv_skills.extract_cv_skills",return_value=SkillSuggestions(("Python","SQL"),False)) as extract, patch("website.job_matching.rank_jobs") as rank:
            response = self.client.post("/job-matching/cv",data={"cv":(BytesIO(b"%PDF-test"),"private-name.pdf")})
        self.assertEqual(response.status_code,200)
        self.assertIn(b"Python, SQL",response.data)
        self.assertNotIn(b"private-name.pdf",response.data)
        self.assertEqual(response.headers["Cache-Control"],"no-store")
        rank.assert_not_called()
        extract.assert_called_once_with(b"%PDF-test")

    def test_non_pdf_extension_rejected(self):
        with patch("website.cv_skills.extract_cv_skills") as extract:
            response=self.client.post("/job-matching/cv",data={"cv":(BytesIO(b"%PDF-test"),"resume.txt")})
        self.assertEqual(response.status_code,200)
        self.assertIn(b"Unable to read this PDF",response.data)
        extract.assert_not_called()

    def test_unreadable_document_shows_message(self):
        with patch("website.cv_skills.extract_cv_skills",side_effect=CVError("no_text")):
            response=self.client.post("/job-matching/cv",data={"cv":(BytesIO(b"%PDF-test"),"resume.pdf")})
        self.assertEqual(response.status_code,200)
        self.assertIn(b"No readable text found",response.data)


if __name__ == "__main__":
    unittest.main()
