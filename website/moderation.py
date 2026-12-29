"""Shared listing visibility and allow-listed moderation/report reasons."""
import hmac
import hashlib
import re

REASONS = (
    ("misleading", "Misleading listing", "إعلان مضلل"),
    ("discrimination", "Discriminatory content", "محتوى تمييزي"),
    ("spam", "Spam or suspected scam", "إعلان مزعج أو احتيال مشتبه به"),
    ("accessibility", "Incorrect accessibility claim", "ادعاء غير دقيق حول تسهيلات الوصول"),
    ("other", "Other listing concern", "مشكلة أخرى في الإعلان"),
)
REASON_CODES = frozenset(item[0] for item in REASONS)
# Only aliases from fixed application code; never accept user input here.
def public_visibility(alias="job"):
    if alias not in ("job", "j"):
        raise ValueError("Invalid table alias")
    return f"NOT EXISTS (SELECT 1 FROM job_moderation m WHERE m.jobID={alias}.jobID AND m.is_hidden=1)"

def hidden_flag(alias="job"):
    return f"CASE WHEN {public_visibility(alias)} THEN 0 ELSE 1 END AS is_hidden"

def token_matches(expected, supplied):
    return bool(isinstance(expected, str) and isinstance(supplied, str) and expected and
                expected.isascii() and supplied.isascii() and len(supplied) <= 128 and hmac.compare_digest(expected, supplied))

def digest_token(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()

def normalize_username(value):
    value = (value or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,40}", value):
        raise ValueError("Use 3–40 letters, digits, dots, underscores or hyphens.")
    return value
