"""Read-only EXPLAIN of representative public-listing queries on the QA DB."""
import getpass
from database_integration import SOURCE, connect, check_tables


def queries():
    from website.accommodations import SELECT_CODES, filter_sql
    from website.moderation import public_visibility
    visibility = public_visibility()
    fields = ("jobID AS jobID, jobtitle AS jobtitle, jobdescription AS jobdescription, "
              "city AS city, salary AS salary, postingdate AS postingdate, " + SELECT_CODES)
    base = f"SELECT {fields} FROM job WHERE status='Open' AND {visibility}"
    order = " ORDER BY postingdate DESC, jobID DESC LIMIT 61"
    feature, params = filter_sql(["remote"])
    return (
        ("Open jobs", base + order, ()),
        ("City and accommodation filter", base + " AND city LIKE %s" + feature + order,
         ("%Irbid%", *params)),
        ("Keyword search", base + " AND (jobtitle LIKE %s OR jobdescription LIKE %s)" + order,
         ("%QA%", "%QA%")),
    )


def explain(cursor):
    for label, query, params in queries():
        cursor.execute("EXPLAIN " + query, params)
        names = [entry[0].lower() for entry in cursor.description]
        print("\n" + label)
        for row in cursor.fetchall():
            plan = dict(zip(names, row))
            print("  table={} access={} key={} estimated_rows={} extra={}".format(
                plan.get("table"), plan.get("type"), plan.get("key"),
                plan.get("rows"), plan.get("extra") or "-"))


def main():
    conn = None
    try:
        password = getpass.getpass("Dedicated QA MySQL password (not root): ")
        conn = connect(password, SOURCE, 3306)
        with conn.cursor() as cur:
            check_tables(cur, SOURCE)
            cur.execute("SET SESSION TRANSACTION READ ONLY")
            explain(cur)
        print("\nPASS | QA query plans captured (no changes)")
        print("REVIEW | Tiny QA fixture; a scan may be optimal here. Benchmark representative data before changing indexes.")
        return 0
    except Exception as exc:
        print("FAIL | " + type(exc).__name__ + " (check QA prerequisites)")
        return 1
    finally:
        if conn is not None:
            conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
