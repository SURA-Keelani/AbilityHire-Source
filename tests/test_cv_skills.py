"""Real synthetic PDF extraction and skill-catalog regression tests."""
import importlib.util
import unittest
from io import BytesIO
from website.cv_skills import suggest_skills, extract_cv_skills, CVError, MAX_CV_BYTES


def sample_pdf(text="Skills: Python, SQL, TensorFlow, Project Management", pages=1, encrypted=False):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer = PdfWriter()
    for _ in range(pages):
        page = writer.add_blank_page(width=612, height=792)
        if text:
            font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                     NameObject("/Subtype"): NameObject("/Type1"),
                                     NameObject("/BaseFont"): NameObject("/Helvetica")})
            page[NameObject("/Resources")] = DictionaryObject({
                NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
            stream = DecodedStreamObject()
            stream.set_data(("BT /F1 12 Tf 30 750 Td (" + text + ") Tj ET").encode("ascii"))
            page[NameObject("/Contents")] = writer._add_object(stream)
    if encrypted:
        writer.encrypt("test-only")
    buffer = BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


class SkillCatalogTests(unittest.TestCase):
    def test_catalog_only(self):
        found = suggest_skills("Example Person. example@example.invalid. Python SQL TensorFlow; Communication skills.")
        self.assertEqual(set(found.skills), {"Python","SQL","TensorFlow","Communication"})
        self.assertNotIn("Example Person", found.skills)

    def test_bilingual_aliases_and_boundaries(self):
        found = suggest_skills("بايثون، تحليل البيانات، JavaScript, C++, C#; javascript")
        self.assertIn("Python", found.skills)
        self.assertIn("Data Analysis", found.skills)
        self.assertIn("JavaScript", found.skills)
        self.assertIn("C++", found.skills)
        self.assertIn("C#", found.skills)
        self.assertNotIn("Java", found.skills)
        self.assertEqual(found.skills.count("JavaScript"), 1)

    def test_size_and_format_rejected(self):
        for bad, expected in [(b"bad","format"), (b"x"*(MAX_CV_BYTES+1),"size")]:
            with self.assertRaisesRegex(CVError, expected):
                extract_cv_skills(bad)


@unittest.skipUnless(importlib.util.find_spec("pypdf"), "optional pypdf not installed")
class PDFTests(unittest.TestCase):
    def test_real_pdf_extraction(self):
        result = extract_cv_skills(sample_pdf())
        self.assertEqual(set(result.skills), {"Python","SQL","TensorFlow","Project Management"})

    def test_image_or_empty_pdf_not_supported(self):
        with self.assertRaisesRegex(CVError,"no_text"):
            extract_cv_skills(sample_pdf(text=""))

    def test_reject_encrypted(self):
        with self.assertRaisesRegex(CVError,"encrypted"):
            extract_cv_skills(sample_pdf(encrypted=True))

    def test_reject_too_many_pages(self):
        with self.assertRaisesRegex(CVError,"pages"):
            extract_cv_skills(sample_pdf(pages=6))

    def test_invalid_pdf(self):
        with self.assertRaisesRegex(CVError,"unreadable"):
            extract_cv_skills(b"%PDF-1.4\ninvalid")


if __name__ == "__main__":
    unittest.main()
