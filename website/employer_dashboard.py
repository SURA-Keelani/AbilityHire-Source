"""Employer-only aggregate views of manual application states."""
from .application_tracking import STATUSES, positive_id


def summarize_pipeline(rows):
    counts = {key: 0 for key, _, _ in STATUSES}
    for row in rows:
        status = row["application_status"]
        if status in counts:
            counts[status] += int(row["total"])
    return {
        "pipeline": [{"status": key, "count": counts[key]} for key, _, _ in STATUSES],
        "application_count": sum(counts.values()),
        "new_count": counts["applied"],
        "review_count": counts["applied"] + counts["under_review"],
    }


def applicant_filters(job_value, status_value):
    """Validate public filter values without changing the owning publisher scope."""
    job = None
    if job_value:
        try:
            job = positive_id(job_value)
        except ValueError:
            job = None
    status = status_value if status_value in {key for key, _, _ in STATUSES} else ""
    return job, status


def filter_applicants(job, status):
    clause, params = "", []
    if job is not None:
        clause += " AND a.jobID=%s"
        params.append(job)
    if status:
        clause += " AND COALESCE(e.status,'applied')=%s"
        params.append(status)
    return clause, params
