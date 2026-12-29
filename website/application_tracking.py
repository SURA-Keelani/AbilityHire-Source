"""Manual application workflow; no model scores or applicant attributes used."""

STATUSES = (
    ("applied", "Applied", "تم التقديم"),
    ("under_review", "Under review", "قيد المراجعة"),
    ("shortlisted", "Shortlisted", "القائمة المختصرة"),
    ("interview", "Interview", "المقابلة"),
    ("accepted", "Accepted", "مقبول"),
    ("rejected", "Rejected", "مرفوض"),
)

TRANSITIONS = {
    "applied": ("under_review", "rejected"),
    "under_review": ("shortlisted", "interview", "rejected"),
    "shortlisted": ("under_review", "interview", "accepted", "rejected"),
    "interview": ("under_review", "accepted", "rejected"),
    "accepted": (),
    "rejected": (),
}


def allowed_transition(current, proposed):
    return proposed in TRANSITIONS.get(current, ())


def positive_id(value):
    try:
        number = int(value)
    except (ValueError, TypeError):
        raise ValueError("Invalid ID") from None
    if not 0 < number <= 2147483647:
        raise ValueError("Invalid ID")
    return number


# Existing applyto may contain duplicate rows. Group each application pair
# without modifying legacy data; the latest event is the manual status.
APPLICATIONS = """
    (SELECT seekerID,jobID,MIN(applytodate) AS applied_date
     FROM applyto GROUP BY seekerID,jobID) a
    JOIN job j ON j.jobID=a.jobID
    LEFT JOIN application_status_events e ON e.eventID=(
        SELECT MAX(e2.eventID) FROM application_status_events e2
        WHERE e2.seekerID=a.seekerID AND e2.jobID=a.jobID
    )
"""
FIELDS = """a.seekerID AS seekerID,a.jobID AS jobID,j.jobtitle AS jobtitle,j.city AS city,
            a.applied_date AS applied_date,j.status AS job_status,
            COALESCE(e.status,'applied') AS application_status,e.created_at AS updated_at"""


def record_status(cursor, publisher_id, seeker_id, job_id, proposed):
    """Caller commits/rolls back; a locked job serializes status writes with applying."""
    cursor.execute("SELECT jobID FROM job WHERE jobID=%s AND publisherID=%s FOR UPDATE",
                   (job_id, publisher_id))
    if not cursor.fetchone():
        return "not_found"
    cursor.execute("SELECT 1 FROM applyto WHERE seekerID=%s AND jobID=%s LIMIT 1",
                   (seeker_id,job_id))
    if not cursor.fetchone():
        return "not_found"
    cursor.execute("""SELECT status FROM application_status_events
                      WHERE seekerID=%s AND jobID=%s ORDER BY eventID DESC LIMIT 1 FOR UPDATE""",
                   (seeker_id,job_id))
    row = cursor.fetchone()
    current = row[0] if row else "applied"
    if not allowed_transition(current, proposed):
        return "invalid"
    cursor.execute("INSERT INTO application_status_events (seekerID,jobID,status) VALUES (%s,%s,%s)",
                   (seeker_id,job_id,proposed))
    return "updated"
