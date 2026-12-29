"""Shared pure text normalization for matching and the isolated PDF worker."""
import re
import unicodedata

MAX_SKILLS = 24
MAX_INPUT_LENGTH = 1500
MAX_JOB_TEXT = 8000
MAX_JOBS = 250

_DIACRITICS = re.compile(r"[\u064b-\u065f\u0670\u0640]")
_ARABIC_MAP = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي"})
# Small, interpretable bilingual vocabulary. Unknown words still use lexical matching.
_ALIASES = {
    "تحليل البيانات": "data analysis",
    "علم البيانات": "data science",
    "تعلم الالة": "machine learning",
    "التعلم الالي": "machine learning",
    "التعلم العميق": "deep learning",
    "الذكاء الاصطناعي": "artificial intelligence",
    "بايثون": "python",
    "جافاسكربت": "javascript",
    "اس كيو ال": "sql",
    "قواعد البيانات": "databases",
    "هندسة البيانات": "data engineering",
    "خدمه العملاء": "customer service",
    "خدمة العملاء": "customer service",
    "ادارة المشاريع": "project management",
    "تصميم واجهات المستخدم": "user interface design",
    "معالجة اللغات الطبيعية": "natural language processing",
    "nlp": "natural language processing",
    "js": "javascript",
    "postgres": "postgresql",
}
_ALIAS_PATTERN = re.compile(
    r"(?<!\w)(?:" + "|".join(re.escape(key) for key in sorted(_ALIASES, key=len, reverse=True)) + r")(?!\w)"
)
# Preserve programming tokens that a default word tokenizer would split (C++, C#, .NET).
_TOKEN = re.compile(r"(?u)(?<!\w)c\+\+(?!\+)|(?<!\w)c#(?!#)|(?<!\w)\.net\b|[\w]+(?:\.[\w]+)*")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text or "").casefold()
    text = _DIACRITICS.sub("", text).translate(_ARABIC_MAP)
    return _ALIAS_PATTERN.sub(lambda match: _ALIASES[match.group(0)], text)


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(normalize_text(text))


def parse_skills(text: str) -> list[str]:
    if len(text or "") > MAX_INPUT_LENGTH:
        raise ValueError("skills input is too long")
    items = []
    seen = set()
    for part in re.split(r"[,،;؛\n]+", text or ""):
        label = part.strip()
        if not label:
            continue
        if len(label) > 80:
            raise ValueError("individual skill is too long")
        key = tuple(tokenize(label))
        if not key or key in seen:
            continue
        seen.add(key)
        items.append(label)
        if len(items) > MAX_SKILLS:
            raise ValueError("too many skills")
    return items


def contains_phrase(tokens: list[str], phrase: list[str]) -> bool:
    return bool(phrase) and any(
        tokens[i:i + len(phrase)] == phrase for i in range(len(tokens) - len(phrase) + 1)
    )


