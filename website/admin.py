"""Separate administrator authentication and reversible listing moderation."""
from .observability import handled_failure
import secrets
import click
import MySQLdb
from flask import (Blueprint, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from . import mysql
from .security import revoke_current
from .accommodations import SELECT_CODES
from .moderation import REASONS, REASON_CODES, public_visibility, hidden_flag, token_matches, digest_token, normalize_username

admin = Blueprint("admin", __name__, url_prefix="/admin")
# A dummy password hash keeps unknown-user verification comparable to known-user verification.
DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(32))

def tr(en, ar):
    return ar if session.get("site_locale") == "ar" else en

def csrf():
    if not session.get("admin_csrf"):
        session["admin_csrf"] = secrets.token_urlsafe(32)
    return session["admin_csrf"]

def require_csrf():
    if not token_matches(session.get("admin_csrf"), request.form.get("admin_csrf")):
        abort(403)

def clear_admin_session():
    locale = session.get("site_locale", "en")
    session.clear()
    session["site_locale"] = locale

@admin.before_request
def protect_admin():
    if request.endpoint == "admin.login":
        return
    if session.get("role") != "admin" or session.get("user_id"):
        if session.get("user_id"):
            abort(403)
        return redirect(url_for("admin.login"))
    token, admin_id = session.get("admin_session"), session.get("admin_id")
    if not isinstance(token, str) or not token.isascii() or len(token) != 43 or not isinstance(admin_id, int):
        clear_admin_session()
        return redirect(url_for("admin.login"))
    cur = None
    try:
        cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        cur.execute("""SELECT admin_id, username FROM admin_users WHERE admin_id=%s AND active=1
                     AND session_digest=%s AND session_until>UTC_TIMESTAMP()""",
                    (admin_id, digest_token(token)))
        g.admin_account = cur.fetchone()
    except Exception:
        handled_failure()
        return render_template("admin_unavailable.html"), 503
    finally:
        if cur is not None: cur.close()
    if not g.admin_account:
        clear_admin_session()
        return redirect(url_for("admin.login"))
    if request.method == "POST":
        require_csrf()

@admin.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response

@admin.route("/login", methods=["GET","POST"])
def login():
    if request.method == "GET":
        return render_template("admin_login.html", admin_csrf=csrf())
    require_csrf()
    username = request.form.get("username", "")
    password = request.form.get("password", "")
    try:
        username = normalize_username(username)
    except ValueError:
        username = ""
    valid_password_length = 1 <= len(password) <= 256
    cur = None
    try:
        conn = mysql.connection
        cur = conn.cursor(MySQLdb.cursors.DictCursor)
        cur.execute("""SELECT admin_id, username, password_hash, active, failed_attempts,
                       (locked_until IS NOT NULL AND locked_until>UTC_TIMESTAMP()) AS locked
                       FROM admin_users WHERE username=%s FOR UPDATE""", (username,))
        row = cur.fetchone()
        checked = valid_password_length and check_password_hash(row["password_hash"] if row else DUMMY_HASH, password)
        if not row or not row["active"] or row["locked"] or not checked:
            if row and row["active"] and not row["locked"]:
                attempts = int(row["failed_attempts"] or 0) + 1
                cur.execute("""UPDATE admin_users SET failed_attempts=%s,
                         locked_until=CASE WHEN %s>=5 THEN DATE_ADD(UTC_TIMESTAMP(),INTERVAL 15 MINUTE) ELSE NULL END
                         WHERE admin_id=%s""", (0 if attempts>=5 else attempts,attempts,row["admin_id"]))
            conn.commit()
            flash(tr("Unable to sign in. Check your credentials or try again later.","تعذر تسجيل الدخول. تحقق من البيانات أو حاول لاحقاً."),"danger")
            return redirect(url_for("admin.login"))
        token = secrets.token_urlsafe(32)
        revoke_current(cur)
        cur.execute("""UPDATE admin_users SET session_digest=%s,
                       session_until=DATE_ADD(UTC_TIMESTAMP(),INTERVAL 60 MINUTE),
                       failed_attempts=0, locked_until=NULL WHERE admin_id=%s""",
                    (digest_token(token),row["admin_id"]))
        conn.commit()
        clear_admin_session()
        session.update(role="admin",admin_id=row["admin_id"],admin_session=token,admin_csrf=secrets.token_urlsafe(32))
        return redirect(url_for("admin.dashboard"))
    except Exception:
        handled_failure()
        if cur is not None: mysql.connection.rollback()
        return render_template("admin_unavailable.html"),503
    finally:
        if cur is not None: cur.close()

@admin.post("/logout")
def logout():
    cur = None
    try:
        cur = mysql.connection.cursor()
        cur.execute("UPDATE admin_users SET session_digest=NULL, session_until=NULL WHERE admin_id=%s AND session_digest=%s",
                    (g.admin_account["admin_id"],digest_token(session["admin_session"])))
        mysql.connection.commit()
    except Exception:
        handled_failure()
        if cur is not None: mysql.connection.rollback()
        return render_template("admin_unavailable.html"),503
    finally:
        if cur is not None: cur.close()
    clear_admin_session()
    return redirect(url_for("admin.login"))

@admin.route("/")
def dashboard():
    cur = None
    try:
        cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        cur.execute(f"""SELECT
            (SELECT COUNT(*) FROM jobseeker) AS seekers,
            (SELECT COUNT(*) FROM jobpublisher) AS employers,
            (SELECT COUNT(*) FROM job WHERE status='Open' AND {public_visibility()}) AS open_jobs,
            (SELECT COUNT(*) FROM job_moderation WHERE is_hidden=1) AS hidden_jobs,
            (SELECT COUNT(*) FROM (SELECT DISTINCT seekerID,jobID FROM applyto) a) AS applications,
            (SELECT COUNT(*) FROM job_reports WHERE reviewed_at IS NULL) AS pending_reports""")
        stats = cur.fetchone()
        state = request.args.get("state","all")
        if state not in ("all","visible","hidden"):
            state="all"
        job_filter = request.args.get("job","")
        try: job_filter = int(job_filter) if job_filter else None
        except (ValueError,TypeError): job_filter = None
        query = f"""SELECT jobID AS jobID,jobtitle AS jobtitle,city AS city,status AS status,
                    jobdescription AS jobdescription,{SELECT_CODES},{hidden_flag()},
                    (SELECT COUNT(*) FROM job_reports r WHERE r.jobID=job.jobID AND r.reviewed_at IS NULL) AS report_count
                    FROM job"""
        conditions, params = [], []
        if job_filter is not None:
            conditions.append("jobID=%s")
            params.append(job_filter if 0<job_filter<=2147483647 else 0)
        if state == "hidden": conditions.append(f"NOT ({public_visibility()})")
        elif state == "visible": conditions.append(f"status='Open' AND {public_visibility()}")
        if conditions: query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY postingdate DESC,jobID DESC LIMIT 101"
        cur.execute(query, params)
        jobs = cur.fetchall()
        cur.execute("""SELECT r.report_id,r.jobID,r.reason,r.created_at,j.jobtitle AS jobtitle
                    FROM job_reports r JOIN job j ON j.jobID=r.jobID WHERE r.reviewed_at IS NULL
                    ORDER BY r.created_at DESC,r.report_id DESC LIMIT 101""")
        reports = cur.fetchall()
        cur.execute("""SELECT jobID,action,reason,created_at FROM admin_audit_events
                     ORDER BY created_at DESC,event_id DESC LIMIT 10""")
        events=cur.fetchall()
        return render_template("admin_dashboard.html",stats=stats,jobs=jobs[:100],reports=reports[:100],
                               limited=len(jobs)>100, reports_limited=len(reports)>100, events=events,state=state,job_filter=job_filter,
                               reasons=REASONS,admin_csrf=csrf(),username=g.admin_account["username"])
    except Exception:
        handled_failure()
        return render_template("admin_unavailable.html"),503
    finally:
        if cur is not None: cur.close()

@admin.post("/jobs/<int:job_id>/moderate")
def moderate(job_id):
    action,reason=request.form.get("action"),request.form.get("reason")
    if action not in ("hide","restore") or (action=="hide" and reason not in REASON_CODES):
        abort(400)
    reason=reason if action=="hide" else "restored"
    cur=None
    try:
        conn=mysql.connection
        cur=conn.cursor()
        # Same row is locked when applying, so a suspension cannot race a new application.
        cur.execute("SELECT jobID FROM job WHERE jobID=%s FOR UPDATE",(job_id,))
        if not cur.fetchone():
            conn.rollback()
            abort(404)
        cur.execute("SELECT is_hidden FROM job_moderation WHERE jobID=%s",(job_id,))
        current=cur.fetchone()
        hidden=action=="hide"
        if bool(current and current[0]) != hidden:
            cur.execute("""INSERT INTO job_moderation (jobID,is_hidden,reason,updated_at) VALUES (%s,%s,%s,UTC_TIMESTAMP())
                         ON DUPLICATE KEY UPDATE is_hidden=%s,reason=%s,updated_at=UTC_TIMESTAMP()""",
                        (job_id,hidden,reason,hidden,reason))
            cur.execute("INSERT INTO admin_audit_events (admin_id,jobID,action,reason) VALUES (%s,%s,%s,%s)",
                        (g.admin_account["admin_id"],job_id,action,reason))
        conn.commit()
        flash(tr("Listing visibility updated.","تم تحديث ظهور الإعلان."),"success")
    except Exception as exc:
        if cur is not None: mysql.connection.rollback()
        if getattr(exc,"code",None)==404: raise
        handled_failure()
        return render_template("admin_unavailable.html"),503
    finally:
        if cur is not None: cur.close()
    return redirect(url_for("admin.dashboard"))

@admin.post("/reports/<int:report_id>/review")
def review(report_id):
    cur=None
    try:
        conn=mysql.connection
        cur=conn.cursor()
        cur.execute("SELECT jobID,reason FROM job_reports WHERE report_id=%s AND reviewed_at IS NULL FOR UPDATE",(report_id,))
        report=cur.fetchone()
        if report:
            cur.execute("UPDATE job_reports SET reviewed_at=UTC_TIMESTAMP(),reviewed_by=%s WHERE report_id=%s",
                        (g.admin_account["admin_id"],report_id))
            cur.execute("INSERT INTO admin_audit_events (admin_id,jobID,action,reason) VALUES (%s,%s,'review_report',%s)",
                        (g.admin_account["admin_id"],report[0],report[1]))
        conn.commit()
        flash(tr("Report marked as reviewed.","تمت مراجعة البلاغ."),"success")
    except Exception:
        handled_failure()
        if cur is not None: mysql.connection.rollback()
        return render_template("admin_unavailable.html"),503
    finally:
        if cur is not None: cur.close()
    return redirect(url_for("admin.dashboard"))

def register_admin_cli(app):
    @app.cli.command("admin-create")
    @click.option("--username",prompt=True)
    @click.password_option(confirmation_prompt=True)
    def create_admin(username,password):
        """Provision an admin locally. There is no public administrator signup."""
        try:
            username=normalize_username(username)
        except ValueError as exc:
            raise click.ClickException(str(exc))
        if len(password)<14 or len(password)>256:
            raise click.ClickException("Use a unique password or passphrase of 14–256 characters.")
        cur=None
        try:
            cur=mysql.connection.cursor()
            cur.execute("INSERT INTO admin_users (username,password_hash) VALUES (%s,%s)",
                        (username,generate_password_hash(password)))
            mysql.connection.commit()
        except Exception:
            if cur is not None: mysql.connection.rollback()
            raise click.ClickException("Unable to create admin. Verify migration, database permissions, and unique username.") from None
        finally:
            if cur is not None: cur.close()
        click.echo("Administrator created. Sign in at /admin/login.")
