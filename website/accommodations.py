"""Employer-reported workplace features, not applicant disability categories."""

OPTIONS = (
    ("remote", "Remote work", "العمل عن بعد"),
    ("wheelchair_access", "Wheelchair-accessible workplace", "مكان عمل مهيأ للكراسي المتحركة"),
    ("screen_reader", "Screen-reader compatible tools", "أدوات متوافقة مع قارئ الشاشة"),
    ("flexible_hours", "Flexible hours", "ساعات عمل مرنة"),
    ("sign_language", "Sign language support", "دعم لغة الإشارة"),
    ("captions", "Captions or text alternatives", "تسميات توضيحية أو بدائل نصية"),
    ("quiet_workspace", "Quiet workspace", "مساحة عمل هادئة"),
)
CODES = frozenset(code for code, _, _ in OPTIONS)

# Aggregate is deliberately scoped to the current public job, not user data.
SELECT_CODES = """(SELECT GROUP_CONCAT(a.feature ORDER BY a.feature)
                     FROM job_accommodations a WHERE a.jobID = job.jobID) AS accommodation_codes"""


def select_features(values):
    """Canonical catalog order. Reject unknown values in employer forms."""
    values = set(values)
    if not values <= CODES:
        raise ValueError("Unknown accommodation")
    return [code for code, _, _ in OPTIONS if code in values]


def filter_sql(features):
    """Every chosen feature must be reported. All values are bound SQL parameters."""
    features = select_features(features)
    clause = "".join(
        " AND EXISTS (SELECT 1 FROM job_accommodations a WHERE a.jobID=job.jobID AND a.feature=%s)"
        for _ in features
    )
    return clause, features


def split_features(codes):
    return set((codes or "").split(",")) & CODES


def matches_features(job, features):
    return set(features) <= split_features(job.get("accommodation_codes"))


def replace_features(cursor, job_id, features):
    """Caller owns the job and wraps this in the posting/update transaction."""
    features = select_features(features)
    cursor.execute("DELETE FROM job_accommodations WHERE jobID=%s", (job_id,))
    if features:
        cursor.executemany("INSERT INTO job_accommodations (jobID,feature) VALUES (%s,%s)",
                           [(job_id, code) for code in features])
