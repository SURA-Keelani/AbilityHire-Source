"""Bounded, local PDF skill suggestion. No CV storage or candidate assessment."""
from dataclasses import dataclass
from io import BytesIO
if __package__:
    from .skill_text import tokenize, contains_phrase, MAX_SKILLS
else:
    # Direct, isolated script execution intentionally does not import Flask.
    from skill_text import tokenize, contains_phrase, MAX_SKILLS

MAX_CV_BYTES = 2 * 1024 * 1024
MAX_CV_PAGES = 5
MAX_PAGE_CONTENT = 1024 * 1024
MAX_EXTRACTED_TEXT = 80000

# Narrow canonical vocabulary, with selected bilingual aliases. Avoid ambiguous
# one-letter languages, names, demographic traits, disabilities, and health terms.
CATALOG = (
    ("Python", ("Python", "بايثون")),
    ("SQL", ("SQL", "اس كيو ال")),
    ("Machine Learning", ("machine learning", "تعلم الآلة", "التعلم الآلي")),
    ("Deep Learning", ("deep learning", "التعلم العميق")),
    ("TensorFlow", ("tensorflow",)),
    ("PyTorch", ("pytorch",)),
    ("Keras", ("keras",)),
    ("Scikit-learn", ("scikit-learn", "sklearn")),
    ("OpenCV", ("opencv",)),
    ("Computer Vision", ("computer vision", "الرؤية الحاسوبية")),
    ("Natural Language Processing", ("natural language processing", "NLP", "معالجة اللغات الطبيعية")),
    ("Pandas", ("pandas",)),
    ("NumPy", ("numpy",)),
    ("Data Analysis", ("data analysis", "data analytics", "تحليل البيانات")),
    ("Data Engineering", ("data engineering", "هندسة البيانات")),
    ("Data Visualization", ("data visualization", "تصور البيانات")),
    ("Data Cleaning", ("data cleaning", "تنظيف البيانات")),
    ("ETL", ("ETL", "extract transform load")),
    ("Excel", ("Excel", "Microsoft Excel", "إكسل")),
    ("Power BI", ("power bi",)),
    ("Tableau", ("tableau",)),
    ("MySQL", ("MySQL",)),
    ("PostgreSQL", ("PostgreSQL", "Postgres")),
    ("MongoDB", ("MongoDB",)),
    ("SQLite", ("SQLite",)),
    ("Apache Spark", ("Apache Spark", "PySpark")),
    ("Apache Airflow", ("Apache Airflow",)),
    ("Git", ("Git", "GitHub")),
    ("Docker", ("Docker",)),
    ("Linux", ("Linux",)),
    ("JavaScript", ("JavaScript", "جافاسكربت")),
    ("TypeScript", ("TypeScript",)),
    ("Java", ("Java",)),
    ("C++", ("C++",)),
    ("C#", ("C#",)),
    ("HTML", ("HTML",)),
    ("CSS", ("CSS",)),
    ("React", ("React", "React.js")),
    ("Node.js", ("Node.js", "NodeJS")),
    ("Flask", ("Flask",)),
    ("Django", ("Django",)),
    ("REST APIs", ("REST API", "REST APIs", "RESTful APIs")),
    ("Software Testing", ("software testing", "unit testing", "اختبار البرمجيات")),
    ("Figma", ("Figma",)),
    ("UI Design", ("UI design", "user interface design", "تصميم واجهات المستخدم")),
    ("UX Design", ("UX design", "user experience design", "تصميم تجربة المستخدم")),
    ("Graphic Design", ("graphic design", "التصميم الجرافيكي")),
    ("Adobe Photoshop", ("Adobe Photoshop", "Photoshop")),
    ("Microsoft Word", ("Microsoft Word",)),
    ("Microsoft PowerPoint", ("PowerPoint",)),
    ("Project Management", ("project management", "إدارة المشاريع")),
    ("Agile", ("Agile", "Scrum")),
    ("Customer Service", ("customer service", "customer support", "خدمة العملاء")),
    ("Communication", ("communication skills", "مهارات التواصل")),
    ("Problem Solving", ("problem solving", "حل المشكلات")),
    ("Teamwork", ("teamwork", "العمل الجماعي")),
    ("Technical Writing", ("technical writing", "الكتابة التقنية")),
    ("Bookkeeping", ("bookkeeping", "مسك الدفاتر")),
    ("Accounting", ("accounting", "المحاسبة")),
    ("Inventory Management", ("inventory management", "إدارة المخزون")),
    ("CRM", ("CRM", "customer relationship management")),
    ("Data Entry", ("data entry", "إدخال البيانات")),
    ("Digital Marketing", ("digital marketing", "التسويق الرقمي")),
    ("Content Writing", ("content writing", "كتابة المحتوى")),
    ("Translation", ("translation", "الترجمة")),
)
_PATTERNS = tuple((label, tuple(tokenize(alias) for alias in aliases))
                  for label, aliases in CATALOG)


class CVError(ValueError):
    """Public error code, never contains uploaded content."""


@dataclass(frozen=True)
class SkillSuggestions:
    skills: tuple[str, ...]
    truncated: bool


def suggest_skills(text):
    tokens = tokenize(text[:MAX_EXTRACTED_TEXT])
    found = [label for label, aliases in _PATTERNS
             if any(contains_phrase(tokens, terms) for terms in aliases)]
    return SkillSuggestions(tuple(found[:MAX_SKILLS]), len(found) > MAX_SKILLS)


def validate_pdf_bytes(data):
    if not isinstance(data, bytes) or not data or len(data) > MAX_CV_BYTES:
        raise CVError("size")
    if not data.startswith(b"%PDF-"):
        raise CVError("format")


def extract_cv_skills(data):
    """Parent entry point: validate and hand bytes to a resource-limited worker."""
    validate_pdf_bytes(data)
    from .cv_isolation import run_pdf_worker
    return run_pdf_worker(data)


def _extract_cv_skills_local(data):
    """Private parser entry point; called only by the standalone worker."""
    validate_pdf_bytes(data)
    try:
        from pypdf import PdfReader
    except ImportError:
        raise CVError("dependency") from None
    try:
        with BytesIO(data) as stream:
            reader = PdfReader(stream, strict=False)
            if reader.is_encrypted:
                raise CVError("encrypted")
            if not 1 <= len(reader.pages) <= MAX_CV_PAGES:
                raise CVError("pages")
            parts = []
            size = 0
            for page in reader.pages:
                content = page.get_contents()
                if content is not None and len(content.get_data()) > MAX_PAGE_CONTENT:
                    raise CVError("complex")
                text = page.extract_text() or ""
                size += len(text)
                if size > MAX_EXTRACTED_TEXT:
                    raise CVError("complex")
                parts.append(text)
            text = "\n".join(parts)
            if not text.strip():
                raise CVError("no_text")
            return suggest_skills(text)
    except CVError:
        raise
    except Exception:
        raise CVError("unreadable") from None
