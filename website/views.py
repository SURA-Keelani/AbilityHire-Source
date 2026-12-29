from .observability import handled_failure
from flask import Blueprint, render_template, redirect, url_for, session, flash, request, current_app
import MySQLdb
from . import mysql
from .security import safe_return  

from flask import jsonify, make_response

from .accommodations import (
    OPTIONS, CODES, SELECT_CODES, select_features, filter_sql, matches_features, replace_features,
)

from .application_tracking import STATUSES, TRANSITIONS, APPLICATIONS, FIELDS, positive_id, record_status
from .employer_dashboard import summarize_pipeline, applicant_filters, filter_applicants
from .accessibility_map import group_jobs
from .moderation import REASONS, REASON_CODES, public_visibility, hidden_flag, token_matches
import secrets
import hmac

views = Blueprint('views', __name__)


@views.app_context_processor
def inject_accommodation_options():
    return {"accommodation_options": OPTIONS, "application_statuses": STATUSES}


@views.route('/accessibility_map')
def accessibility_map():
    selected_features = select_features(v for v in request.args.getlist('accommodations') if v in CODES)
    selected_city = request.args.get('city', '')[:260]
    groups, database_error, limited = [], False, False
    cursor = None
    try:
        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        clause, params = filter_sql(selected_features)
        cursor.execute(f"""SELECT jobID AS jobID, jobtitle AS jobtitle, city AS city, {SELECT_CODES}
                           FROM job WHERE status = 'Open' AND {public_visibility()}{clause}
                           ORDER BY postingdate DESC, jobID DESC LIMIT 201""", params)
        rows = cursor.fetchall()
        limited = len(rows) > 200
        groups = group_jobs(rows[:200])
    except Exception:
        handled_failure()
        database_error = True
    finally:
        if cursor is not None:
            cursor.close()
    selected = next((group for group in groups if group['key'] == selected_city), None)
    visible = ([selected] if selected else []) if selected_city else groups
    preview = selected if selected_city else next((group for group in groups if group['mapped']), None)
    # Remote map requests only after the explicit "Load map" action.
    show_map = bool(preview and preview['mapped'] and request.args.get('map') == '1')
    response = make_response(render_template('accessibility_map.html', groups=groups,
        visible=visible, preview=preview, show_map=show_map, selected_city=selected_city,
        selected_features=selected_features, database_error=database_error, limited=limited,
        total_jobs=sum(len(group['jobs']) for group in groups)))
    response.headers['Cache-Control'] = 'no-store'
    return response


@views.route('/accessibility_map_v2')
def accessibility_map_v2():
    return redirect(url_for('views.accessibility_map'))


# Temporary test route for forget_password.html
@views.route('/test_forget_password')
def test_forget_password():
    return render_template('forget_password.html')


@views.route('/test_accessibility_map')
def test_accessibility_map():
    return redirect(url_for('views.accessibility_map'))


@views.route('/api/cities')
def api_cities():
    # Public job cities only: never enumerate job-seeker profile locations.
    cursor = None
    try:
        cursor = mysql.connection.cursor()
        cursor.execute(f"SELECT DISTINCT city FROM job WHERE status = 'Open' AND {public_visibility()} AND city IS NOT NULL AND city != '' ORDER BY city ASC LIMIT 200")
        return jsonify({'cities': [row[0] for row in cursor.fetchall()]})
    except Exception:
        handled_failure()
        return jsonify({'error': 'Database operation failed'}), 500
    finally:
        if cursor is not None:
            cursor.close()


@views.route('/api/accessible_locations', methods=['GET'])
def api_accessible_locations():
    # Legacy place records have not been verified for publication.
    return jsonify({'error': 'Legacy places API retired; use the public job accessibility map.'}), 410


def get_favorite_job_ids(user_id, role):
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT job_id FROM favorites
        WHERE user_id = %s AND role = %s
    """, (user_id, role))
    rows = cur.fetchall()
    cur.close()
    return {row[0] for row in rows}

@views.route('/add_favorite', methods=['POST'])
def add_favorite():
    if 'user_id' not in session or 'role' not in session:
        flash("You must be logged in.", "warning")
        return redirect(url_for('auth.login'))
    user_id = session['user_id']
    role = session['role']
    job_id = request.form.get('job_id')
    if not job_id:
        flash("No job specified.", "warning")
        return redirect(safe_return(request.referrer,request.host_url,url_for('views.public_jobs')))
    try:
        cur = mysql.connection.cursor()
        cur.execute("INSERT IGNORE INTO favorites (user_id, job_id, role) VALUES (%s, %s, %s)", (user_id, job_id, role))
        mysql.connection.commit()
        cur.close()
        flash("Job added to favorites!", "success")
    except Exception as e:
        handled_failure()
        flash('Unable to save this job.', 'danger')
    return redirect(safe_return(request.referrer,request.host_url,url_for('views.public_jobs')))

@views.route('/remove_favorite', methods=['POST'])
def remove_favorite():
    if 'user_id' not in session or 'role' not in session:
        flash("You must be logged in.", "warning")
        return redirect(url_for('auth.login'))
    user_id = session['user_id']
    role = session['role']
    job_id = request.form.get('job_id')
    if not job_id:
        flash("No job specified.", "warning")
        return redirect(safe_return(request.referrer,request.host_url,url_for('views.public_jobs')))
    try:
        cur = mysql.connection.cursor()
        cur.execute("DELETE FROM favorites WHERE user_id = %s AND job_id = %s AND role = %s", (user_id, job_id, role))
        mysql.connection.commit()
        cur.close()
        flash("Job removed from favorites.", "success")
    except Exception as e:
        handled_failure()
        flash('Unable to remove this job.', 'danger')
    return redirect(safe_return(request.referrer,request.host_url,url_for('views.public_jobs')))

@views.route('/favorites')
def favorites():
    if 'user_id' not in session or 'role' not in session:
        flash("Session missing user_id or role", "danger")
        return redirect(url_for('auth.login'))
    user_id = session['user_id']
    role = session['role']
    try:
        cur = mysql.connection.cursor()
        cur.execute(f"""
            SELECT j.jobID, j.jobtitle, j.city, j.salary, j.postingdate, j.status, j.disability_type
            FROM favorites f
            JOIN job j ON f.job_id = j.jobID
            WHERE f.user_id = %s AND f.role = %s AND {public_visibility("j")}
            ORDER BY f.created_at DESC
        """, (user_id, role))
        favorite_jobs_raw = cur.fetchall()
        cur.close()
        # Convert to list of dicts for template
        favorite_jobs = []
        for job in favorite_jobs_raw:
            favorite_jobs.append({
                'jobID': job[0],
                'jobtitle': job[1],
                'city': job[2],
                'salary': f"{job[3]:,.0f}",
                'postingdate': job[4].strftime('%b %d, %Y'),
                'status': job[5],
                'disability_type': job[6]
            })
        return render_template('favorites.html', favorite_jobs=favorite_jobs, role=role)
    except Exception as e:
        handled_failure()
        flash('Unable to load saved jobs.', 'danger')
        return redirect(url_for('views.home'))

@views.app_context_processor
def inject_unread_notifications():
    return dict(unread_notifications=unread_notification_count())


def unread_notification_count():
    if not session.get('user_id'):
        return 0
    role = session.get('role')
    if role not in ('seeker','publisher'):
        return 0
    cursor = None
    try:
        cursor = mysql.connection.cursor()
        if role == 'publisher':
            cursor.execute("""SELECT COUNT(*) FROM notifications n JOIN job j ON n.job_id=j.jobID
                              WHERE n.receiver_id=%s AND j.publisherID=%s AND n.status='unread'""",
                           (session['user_id'],session['user_id']))
        else:
            cursor.execute("""SELECT COUNT(*) FROM application_status_events e
                              WHERE e.seekerID=%s AND e.read_at IS NULL AND EXISTS
                              (SELECT 1 FROM applyto a WHERE a.seekerID=e.seekerID AND a.jobID=e.jobID)""",
                           (session['user_id'],))
        return cursor.fetchone()[0]
    except Exception:
        handled_failure()
        return 0
    finally:
        if cursor is not None:
            cursor.close()


def tracking_token():
    if not session.get('tracking_token'):
        session['tracking_token'] = secrets.token_urlsafe(32)
    return session['tracking_token']


def valid_tracking_token():
    supplied = request.form.get('tracking_token', '')
    expected = session.get('tracking_token')
    return bool(expected and hmac.compare_digest(expected.encode('utf-8'), supplied.encode('utf-8')))



@views.route('/user_training')
def user_training():
    if 'user_id' not in session:
        flash("Please login to access user training.", "warning")
        return redirect(url_for('auth.login'))
    return render_template('user_training.html')

@views.route('/')
def home():
    return render_template("home.html")


@views.route('/employers')
def employers():
    return render_template('employers.html')


@views.route('/jobs', methods=['GET', 'POST'])
def public_jobs():
    fields = request.form if request.method == 'POST' else request.args
    q = fields.get('q', '').strip()[:120]
    location = fields.get('location', '').strip()[:120]
    selected_features = select_features(v for v in fields.getlist('accommodations') if v in CODES)
    listing_id = None
    if fields.get('job_id'):
        try:
            listing_id = positive_id(fields.get('job_id'))
        except ValueError:
            listing_id = 0
    jobs, favorites, database_error = [], set(), False
    cursor = None
    try:
        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        query = f"""SELECT jobID AS jobID, jobtitle AS jobtitle, jobdescription AS jobdescription, city AS city, salary AS salary, postingdate AS postingdate, {SELECT_CODES}
                   FROM job WHERE status = 'Open' AND {public_visibility()}"""
        params = []
        if fields.get('job_id'):
            query += ' AND jobID = %s'
            params.append(listing_id or 0)
        if q:
            query += " AND (jobtitle LIKE %s OR jobdescription LIKE %s)"
            params.extend([f'%{q}%', f'%{q}%'])
        if location:
            query += " AND city LIKE %s"
            params.append(f'%{location}%')
        clause, feature_params = filter_sql(selected_features)
        query += clause
        params.extend(feature_params)
        query += " ORDER BY postingdate DESC, jobID DESC LIMIT 61"
        cursor.execute(query, params)
        jobs = cursor.fetchall()
        if session.get('role') == 'seeker' and session.get('user_id'):
            favorites = get_favorite_job_ids(session['user_id'], 'seeker')
    except Exception:
        handled_failure()
        database_error = True
        jobs = []
    finally:
        if cursor is not None:
            cursor.close()
    report_token = None
    if session.get("role") == "seeker" and session.get("user_id"):
        if not session.get("report_token"):
            session["report_token"] = secrets.token_urlsafe(32)
        report_token = session["report_token"]
    response = make_response(render_template('public_jobs.html', report_token=report_token, report_reasons=REASONS, jobs=jobs[:60], q=q,
                           location=location, favorites=favorites,
                           limited=len(jobs) > 60, database_error=database_error,
                           selected_features=selected_features))
    response.headers['Cache-Control'] = 'no-store'
    return response


@views.post('/jobs/<int:job_id>/report')
def report_job(job_id):
    if session.get('role') != 'seeker' or not session.get('user_id'):
        return redirect(url_for('auth.login'))
    if not token_matches(session.get('report_token'), request.form.get('report_token')):
        return ('Invalid form token', 403)
    reason = request.form.get('reason')
    if reason not in REASON_CODES:
        return ('Invalid report reason', 400)
    cur = None
    try:
        conn = mysql.connection
        cur = conn.cursor()
        cur.execute(f"SELECT jobID FROM job WHERE jobID=%s AND status='Open' AND {public_visibility()} FOR UPDATE", (job_id,))
        if not cur.fetchone():
            conn.rollback()
            flash('This listing is no longer available.', 'warning')
            return redirect(url_for('views.public_jobs'))
        cur.execute("""INSERT INTO job_reports (jobID,seekerID,reason) VALUES (%s,%s,%s)
                     ON DUPLICATE KEY UPDATE report_id=report_id""", (job_id,session['user_id'],reason))
        conn.commit()
        flash('Report recorded for manual review.','success')
    except Exception:
        handled_failure()
        if cur is not None: mysql.connection.rollback()
        flash('Unable to record report.','danger')
    finally:
        if cur is not None: cur.close()
    return redirect(url_for('views.public_jobs',job_id=job_id))


@views.route('/job-matching', methods=['GET', 'POST'])
def job_matching():
    from .job_matching import parse_skills, rank_jobs, MAX_JOBS
    from .matching_demo import DEMO_JOBS

    selected_features = []
    entered = ""
    location = ""
    mode = "live"
    method = "lexical"
    engine = "lexical"
    fallback = False
    vector_fallback = False
    vector_disabled = False
    vector_stats = None
    results = []
    skills = []
    error = None
    eligible = 0
    limited = False
    submitted = request.method == 'POST'
    if submitted:
        selected_features = select_features(v for v in request.form.getlist('accommodations') if v in CODES)
        entered = request.form.get('skills', '')
        location = request.form.get('location', '').strip()[:120]
        mode = 'demo' if request.form.get('mode') == 'demo' else 'live'
        method = request.form.get('method', 'lexical')
        if method not in ('lexical', 'semantic', 'vector'):
            method = 'lexical'
        if method == 'vector' and not current_app.config['VECTOR_MATCHING_ENABLED']:
            method = 'semantic'
            vector_disabled = True
        try:
            skills = parse_skills(entered)
            if not skills:
                error = 'empty'
        except ValueError:
            error = 'invalid'
        if not error:
            jobs = []
            if mode == 'demo':
                jobs = [job for job in DEMO_JOBS if (not location or location.casefold() in job['city'].casefold())
                        and matches_features(job, selected_features)]
            else:
                cursor = None
                try:
                    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
                    query = f"""SELECT jobID AS jobID, jobtitle AS jobtitle,
                               jobdescription AS jobdescription, city AS city, {SELECT_CODES}
                               FROM job WHERE status = 'Open' AND {public_visibility()}"""
                    params = []
                    if location:
                        query += " AND city LIKE %s"
                        params.append(f'%{location}%')
                    clause, feature_params = filter_sql(selected_features)
                    query += clause
                    params.extend(feature_params)
                    query += " ORDER BY postingdate DESC, jobID DESC LIMIT %s"
                    params.append(MAX_JOBS + 1)
                    cursor.execute(query, params)
                    jobs = cursor.fetchall()
                except Exception:
                    handled_failure()
                    error = 'database'
                finally:
                    if cursor is not None:
                        cursor.close()
            if not error:
                limited = len(jobs) > MAX_JOBS
                jobs = jobs[:MAX_JOBS]
                eligible = len(jobs)
                if method == 'vector':
                    from .vector_matching import rank_with_vectors, VectorUnavailable
                    from .semantic_matching import rank_semantically, SemanticUnavailable
                    try:
                        results, vector_stats = rank_with_vectors(skills, jobs, mode)
                        engine = 'vector'
                    except VectorUnavailable:
                        vector_fallback = True
                        engine = 'semantic'
                        try:
                            results = rank_semantically(skills, jobs, cache_jobs=True)
                        except SemanticUnavailable:
                            engine = 'lexical'
                            fallback = True
                            results = rank_jobs(skills, jobs)
                elif method == 'semantic':
                    from .semantic_matching import rank_semantically, SemanticUnavailable
                    engine = 'semantic'
                    try:
                        results = rank_semantically(skills, jobs, cache_jobs=True)
                    except SemanticUnavailable:
                        engine = 'lexical'
                        fallback = True
                        results = rank_jobs(skills, jobs)
                else:
                    results = rank_jobs(skills, jobs)

    response = make_response(render_template(
        'job_matching.html', entered=entered[:1500], location=location,
        mode=mode, results=results, error=error, eligible=eligible,
        submitted=submitted, limited=limited, skills=skills,
        method=method, engine=engine, fallback=fallback,
        vector_fallback=vector_fallback, vector_disabled=vector_disabled, vector_stats=vector_stats,
        selected_features=selected_features))
    # Do not cache or persist the skills submitted to the recommendation page.
    response.headers['Cache-Control'] = 'no-store'
    return response


@views.route('/job-matching/cv', methods=['POST'])
def cv_skill_suggestions():
    from werkzeug.exceptions import RequestEntityTooLarge
    from .cv_skills import extract_cv_skills, CVError, MAX_CV_BYTES

    entered = ""
    status = "missing"
    truncated = False
    result_count = 0
    try:
        # Limit the complete multipart body as well as the actual document.
        if request.content_length is None or request.content_length > MAX_CV_BYTES + 65536:
            raise CVError("size")
        uploads = request.files.getlist("cv")
        if len(uploads) > 1 or any(name != "cv" for name in request.files):
            raise CVError("multiple")
        upload = uploads[0] if uploads else None
        if upload is not None:
            try:
                if not upload.filename or not upload.filename.lower().endswith(".pdf"):
                    raise CVError("format")
                suggestions = extract_cv_skills(upload.stream.read(MAX_CV_BYTES + 1))
            finally:
                upload.close()
            entered = ", ".join(suggestions.skills)
            result_count = len(suggestions.skills)
            truncated = suggestions.truncated
            status = "success" if result_count else "no_skills"
    except RequestEntityTooLarge:
        status = "size"
    except CVError as exc:
        status = str(exc)
    # Never persist the CV, filename, full text, or extracted skills in a session.
    # Return only whitelisted suggestions; a separate form submission starts matching.
    response = make_response(render_template(
        'job_matching.html', entered=entered, location='', mode='live',
        results=[], error=None, eligible=0, submitted=False, limited=False,
        skills=[], method='lexical', engine='lexical', fallback=False,
        vector_fallback=False, vector_stats=None, selected_features=[],
        cv_status=status, cv_count=result_count, cv_truncated=truncated))
    response.headers['Cache-Control'] = 'no-store'
    return response


@views.route('/seekerdashboard')
def seekerdashboard():
    if 'user_id' not in session or session.get('role') != 'seeker':
        return redirect(url_for('auth.login'))

    try:
        # Fetch seeker's first name and city from database
        cur = mysql.connection.cursor()
        cur.execute("SELECT fname, city FROM jobseeker WHERE seekerID = %s", (session['user_id'],))
        seeker = cur.fetchone()
        
        if seeker:
            user_name = seeker[0]
            user_city = seeker[1]
            
            session['basic_info'] = {'first_name': user_name}
            
            # Fetch recommended jobs based on city including disability_type
            job_query = f"""
                SELECT jobID, jobtitle, jobdescription, city, salary, postingdate, status, disability_type
                FROM job 
                WHERE status = 'Open' AND {public_visibility()} AND city = %s
                ORDER BY postingdate DESC
                LIMIT 3
            """
            cur.execute(job_query, (user_city,))
            recommended_jobs = cur.fetchall()
            
            # Format job data
            jobs = []
            for job in recommended_jobs:
                jobs.append({
                    'jobID': job[0],
                    'jobtitle': job[1],
                    'city': job[3],
                    'salary': f"{job[4]:,.0f}",
                    'postingdate': job[5].strftime('%b %d, %Y'),
                    'disability_type': job[7]
                })
            
            # Get list of applied jobs with job's disability type and publisherid
            cur.execute("""
                SELECT j.jobID,j.jobtitle,j.city,j.salary,j.postingdate,j.status,j.publisherid,
                       COALESCE(e.status,'applied')
                FROM (SELECT seekerID,jobID,MIN(applytodate) AS applytodate FROM applyto GROUP BY seekerID,jobID) a
                JOIN job j ON a.jobID=j.jobID
                LEFT JOIN application_status_events e ON e.eventID=(
                    SELECT MAX(e2.eventID) FROM application_status_events e2
                    WHERE e2.seekerID=a.seekerID AND e2.jobID=a.jobID)
                WHERE a.seekerID=%s ORDER BY a.applytodate DESC
            """, (session['user_id'],))
            applied_jobs_raw = cur.fetchall()
            
            applied_jobs = []
            for job in applied_jobs_raw:
                applied_jobs.append({
                    'jobID': job[0],
                    'jobtitle': job[1],
                    'city': job[2],
                    'salary': f"{job[3]:,.0f}",
                    'postingdate': job[4].strftime('%b %d, %Y'),
                    'status': job[5],
                    'publisherid': job[6],
                    'application_status': job[7]
                })
            
            # Get application count
            application_count = len(applied_jobs)

            # Get favorite job IDs for seeker
            favorite_job_ids = get_favorite_job_ids(session['user_id'], 'seeker')
        else:
            user_name = 'Guest'
            jobs = []
            applied_jobs = []
            application_count = 0
            favorite_job_ids = set()

        cur.close()
        return render_template('seekerdashboard.html', 
                             user=user_name, 
                             recommended_jobs=jobs,
                             applied_jobs=applied_jobs,
                             application_count=application_count,
                             favorite_job_ids=favorite_job_ids)
    
    except Exception as e:
        handled_failure()
        flash('Unable to load dashboard.', 'danger')
        return redirect(url_for('auth.login'))

@views.route('/notifications/count')
def notifications_count():
    response = jsonify({'unread_count': unread_notification_count()})
    response.headers['Cache-Control'] = 'no-store'
    return response



@views.route('/notifications')
def notifications():
    role = session.get('role')
    if not session.get('user_id') or role not in ('publisher','seeker'):
        return redirect(url_for('auth.login'))
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        if role == 'publisher':
            cur.execute("""SELECT n.id,n.message,n.status,n.timestamp,n.type,j.jobtitle
                           FROM notifications n JOIN job j ON n.job_id=j.jobID
                           WHERE n.receiver_id=%s AND j.publisherID=%s
                           ORDER BY n.timestamp DESC LIMIT 50""",(session['user_id'],session['user_id']))
        else:
            cur.execute("""SELECT e.eventID AS id,e.status AS application_status,e.created_at AS timestamp,
                           IF(e.read_at IS NULL,'unread','read') AS status,'application_status' AS type,j.jobtitle
                           FROM application_status_events e JOIN job j ON e.jobID=j.jobID
                           WHERE e.seekerID=%s AND EXISTS
                           (SELECT 1 FROM applyto a WHERE a.seekerID=e.seekerID AND a.jobID=e.jobID)
                           ORDER BY e.eventID DESC LIMIT 50""",(session['user_id'],))
        items = cur.fetchall()
        response = make_response(render_template('notifications.html',notifications=items,tracking_token=tracking_token()))
        response.headers['Cache-Control'] = 'no-store'
        return response
    except Exception:
        handled_failure()
        flash('Unable to load notifications.','danger')
        return redirect(url_for('views.publisher_dashboard' if role=='publisher' else 'views.seekerdashboard'))
    finally:
        cur.close()



@views.route('/notifications/mark_all_read', methods=['POST'])
def mark_all_read():
    role = session.get('role')
    if not session.get('user_id') or role not in ('publisher','seeker'):
        return redirect(url_for('auth.login'))
    if not valid_tracking_token():
        flash('Please reload the page and try again.', 'warning')
        return redirect(url_for('views.notifications'))
    cur = mysql.connection.cursor()
    try:
        if role == 'publisher':
            cur.execute("""UPDATE notifications n JOIN job j ON n.job_id=j.jobID
                            SET n.status='read' WHERE n.receiver_id=%s AND j.publisherID=%s AND n.status='unread'""",
                        (session['user_id'],session['user_id']))
        else:
            cur.execute("""UPDATE application_status_events e SET read_at=CURRENT_TIMESTAMP
                           WHERE e.seekerID=%s AND e.read_at IS NULL
                           AND EXISTS (SELECT 1 FROM applyto a WHERE a.seekerID=e.seekerID AND a.jobID=e.jobID)""",
                        (session['user_id'],))
        mysql.connection.commit()
    except Exception:
        handled_failure()
        mysql.connection.rollback()
        flash('Unable to update notifications.','danger')
    finally:
        cur.close()
    return redirect(url_for('views.notifications'))


@views.route('/my-applications')
def my_applications():
    if not session.get('user_id') or session.get('role') != 'seeker':
        return redirect(url_for('auth.login'))
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute(f"""SELECT {FIELDS} FROM {APPLICATIONS}
                        WHERE a.seekerID=%s ORDER BY a.applied_date DESC,a.jobID DESC LIMIT 101""",
                    (session['user_id'],))
        applications = cur.fetchall()
        cur.execute("""SELECT e.jobID AS jobID,e.status AS status,e.created_at AS created_at
                       FROM application_status_events e WHERE e.seekerID=%s AND EXISTS
                       (SELECT 1 FROM applyto a WHERE a.seekerID=e.seekerID AND a.jobID=e.jobID)
                       ORDER BY e.eventID DESC LIMIT 500""",(session['user_id'],))
        history = {}
        for event in cur.fetchall():
            timeline = history.setdefault(event['jobID'],[])
            if len(timeline)<5:
                timeline.append(event)
        response = make_response(render_template('my_applications.html', applications=applications[:100],
                limited=len(applications)>100, history=history, load_error=False))
    except Exception:
        handled_failure()
        response = make_response(render_template('my_applications.html', applications=[],limited=False,history={},load_error=True))
    finally:
        cur.close()
    response.headers['Cache-Control'] = 'no-store'
    return response


@views.route('/applicants')
def applicants():
    if not session.get('user_id') or session.get('role') != 'publisher':
        return redirect(url_for('auth.login'))
    selected_job, selected_status = applicant_filters(request.args.get('job'), request.args.get('status'))
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute("SELECT jobID AS jobID, jobtitle AS jobtitle FROM job WHERE publisherID=%s ORDER BY jobtitle,jobID",
                    (session['user_id'],))
        job_choices = cur.fetchall()
        clause, params = filter_applicants(selected_job, selected_status)
        cur.execute(f"""SELECT {FIELDS},s.fname AS fname,s.lname AS lname FROM {APPLICATIONS}
                        JOIN jobseeker s ON s.seekerID=a.seekerID
                        WHERE j.publisherID=%s {clause}
                        ORDER BY a.applied_date DESC,a.jobID DESC,a.seekerID DESC LIMIT 101""",
                    (session['user_id'], *params))
        applications = cur.fetchall()
        response = make_response(render_template('applicants.html', applications=applications[:100],
                limited=len(applications)>100, transitions=TRANSITIONS, tracking_token=tracking_token(),
                load_error=False, job_choices=job_choices, selected_job=selected_job, selected_status=selected_status))
    except Exception:
        handled_failure()
        response = make_response(render_template('applicants.html',applications=[],limited=False,transitions=TRANSITIONS,
                tracking_token=tracking_token(),load_error=True,job_choices=[],selected_job=selected_job,selected_status=selected_status))
    finally:
        cur.close()
    response.headers['Cache-Control'] = 'no-store'
    return response



@views.route('/applicants/status', methods=['POST'])
def update_application_status():
    if not session.get('user_id') or session.get('role') != 'publisher':
        return redirect(url_for('auth.login'))
    if not valid_tracking_token():
        flash('Please reload the page and try again.', 'warning')
        return redirect(url_for('views.applicants'))
    try:
        seeker_id = positive_id(request.form.get('seeker_id'))
        job_id = positive_id(request.form.get('job_id'))
        proposed = request.form.get('status','')
    except ValueError:
        flash('Invalid application.', 'warning')
        return redirect(url_for('views.applicants'))
    cur = mysql.connection.cursor()
    try:
        outcome = record_status(cur,session['user_id'],seeker_id,job_id,proposed)
        if outcome == 'updated':
            mysql.connection.commit()
            flash('Application status updated. The applicant has a new notification.', 'success')
        else:
            mysql.connection.rollback()
            flash('Application not found or status change not allowed.', 'warning')
    except Exception:
        handled_failure()
        mysql.connection.rollback()
        flash('Unable to update application status.', 'danger')
    finally:
        cur.close()
    selected_job, selected_status = applicant_filters(request.form.get('return_job'), request.form.get('return_status'))
    return redirect(url_for('views.applicants', job=selected_job, status=selected_status or None))



@views.route('/publisherdashboard')
def publisher_dashboard():
    if not session.get('user_id') or session.get('role') != 'publisher':
        return redirect(url_for('auth.login'))
    owner_id = session['user_id']
    cur = None
    try:
        cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        cur.execute("SELECT fname AS fname FROM jobpublisher WHERE publisherID=%s", (owner_id,))
        publisher = cur.fetchone()
        if not publisher:
            return redirect(url_for('auth.login'))

        cur.execute(f"""SELECT COUNT(*) AS job_count,
                        COALESCE(SUM(status='Open' AND {public_visibility()}),0) AS open_jobs_count
                       FROM job WHERE publisherID=%s""",(owner_id,))
        stats = cur.fetchone()
        cur.execute(f"""SELECT COALESCE(e.status,'applied') AS application_status,COUNT(*) AS total
                        FROM {APPLICATIONS} WHERE j.publisherID=%s
                        GROUP BY COALESCE(e.status,'applied')""",(owner_id,))
        pipeline = summarize_pipeline(cur.fetchall())

        cur.execute(f"""SELECT j.jobID AS jobID,j.jobtitle AS jobtitle,j.city AS city,j.status AS status,{hidden_flag("j")},
                       (SELECT COUNT(DISTINCT a.seekerID) FROM applyto a WHERE a.jobID=j.jobID) AS applicant_count
                       FROM job j WHERE j.publisherID=%s
                       ORDER BY j.postingdate DESC,j.jobID DESC LIMIT 8""",(owner_id,))
        jobs = cur.fetchall()
        cur.execute(f"""SELECT {FIELDS},s.fname AS fname,s.lname AS lname FROM {APPLICATIONS}
                        JOIN jobseeker s ON a.seekerID=s.seekerID WHERE j.publisherID=%s
                        ORDER BY COALESCE(e.created_at,a.applied_date) DESC,a.jobID DESC,a.seekerID DESC LIMIT 5""",
                    (owner_id,))
        recent = cur.fetchall()
        data = {'fname': publisher['fname'], 'job_count': int(stats['job_count']),
                'open_jobs_count': int(stats['open_jobs_count']), 'jobs_posted': jobs,
                'applications': recent, **pipeline}
        response = make_response(render_template('publisherdashboard.html', publisher=data, load_error=False))
    except Exception:
        handled_failure()
        response = make_response(render_template('publisherdashboard.html', publisher=None, load_error=True))
    finally:
        if cur is not None:
            cur.close()
    response.headers['Cache-Control'] = 'no-store'
    return response



@views.route('/about')
def about():
    return render_template('about.html')


@views.route('/setting', methods=['GET', 'POST'])
def setting():
    if 'user_id' not in session or session.get('role') not in ('seeker','publisher'):
        return redirect(url_for('auth.login'))

    user_id = session['user_id']
    role = session['role']
    conn = mysql.connection
    cursor = None  # Initialize cursor

    try:
        if request.method == 'POST':
            cursor = conn.cursor()
            font_size = request.form.get('fontSize', '16px')
            if font_size not in ('16px','18px','20px'):
                font_size = '16px'
            notifications = 1 if request.form.get('notifications') == 'on' else 0

            # Determine which column to use based on role
            if role == 'seeker':
                cursor.execute("""
                    INSERT INTO user_settings (seeker_id, font_size, notifications)
                    VALUES (%s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                    font_size = VALUES(font_size),
                    notifications = VALUES(notifications)
                """, (user_id, font_size, notifications))
            elif role == 'publisher':
                cursor.execute("""
                    INSERT INTO user_settings (publisher_id, font_size, notifications)
                    VALUES (%s, %s, %s)
                    ON DUPLICATE KEY UPDATE
                    font_size = VALUES(font_size),
                    notifications = VALUES(notifications)
                """, (user_id, font_size, notifications))
            
            conn.commit()
            flash('Settings saved successfully!', 'success')
            return redirect(url_for('views.setting'))

        # GET Request Handling
        cursor = conn.cursor()
        if role == 'seeker':
            cursor.execute("""
                SELECT font_size, notifications 
                FROM user_settings 
                WHERE seeker_id = %s
            """, (user_id,))
        elif role == 'publisher':
            cursor.execute("""
                SELECT font_size, notifications 
                FROM user_settings 
                WHERE publisher_id = %s
            """, (user_id,))
        
        settings = cursor.fetchone()
        default_settings = {'font_size': '16px', 'notifications': True}

        return render_template('setting.html',
            font_size=settings[0] if settings else default_settings['font_size'],
            notifications='on' if (settings[1] if settings else default_settings['notifications']) else 'off',
            role=role)

    except Exception as e:
        handled_failure()
        conn.rollback()
        flash('Unable to load or save settings.', 'danger')
        return redirect(url_for('views.publisher_dashboard' if role == 'publisher' else 'views.seekerdashboard'))
    
    finally:
        if cursor:
            cursor.close()


@views.route('/searchjob')
def searchjob():
    return redirect(url_for('views.public_jobs', q=request.args.get('keywords','')[:120],
                            location=request.args.get('location','')[:120]))


@views.route('/profile')
def profile():
    return account_profile('seeker')


def account_profile(role):
    if not session.get('user_id') or session.get('role') != role:
        return redirect(url_for('auth.login'))
    publisher = role == 'publisher'
    table,key = ('jobpublisher','publisherID') if publisher else ('jobseeker','seekerID')
    names = ['fname','lname','email','phone','city'] + (['address','country'] if publisher else [])
    columns = 'fname,lname,email,phoneNumber,city' + (',address,country' if publisher else '')
    cur = mysql.connection.cursor()
    try:
        cur.execute(f"SELECT {columns} FROM {table} WHERE {key}=%s", (session['user_id'],))
        row = cur.fetchone()
        if not row:
            return redirect(url_for('auth.login'))
        return render_template('publisherprofileaccount.html' if publisher else 'seekerprofileaccount.html', **dict(zip(names,row)))
    finally:
        cur.close()


@views.route('/editprofile', methods=['GET', 'POST'])
def editprofile():
    return edit_account_profile('seeker')


def edit_account_profile(role):
    if not session.get('user_id') or session.get('role') != role:
        return redirect(url_for('auth.login'))
    publisher = role == 'publisher'
    table,key = ('jobpublisher','publisherID') if publisher else ('jobseeker','seekerID')
    endpoint = 'views.publisher_profile' if publisher else 'views.profile'
    edit_endpoint = 'views.edit_publisher_profile' if publisher else 'views.editprofile'
    cur = mysql.connection.cursor()
    try:
        if request.method == 'POST':
            fname,lname,phone,city = [request.form.get(k,'').strip() for k in ('firstName','lastName','phone','city')]
            if not all((fname,lname,phone,city)) or len(fname)>50 or len(lname)>50 or len(phone)>15 or len(city)>255:
                flash('Please provide valid profile details.','warning')
                return redirect(url_for(edit_endpoint))
            fields = 'fname=%s,lname=%s,phoneNumber=%s,city=%s'
            params = [fname,lname,phone,city]
            if publisher:
                fields += ',address=%s,country=%s'
                params += [request.form.get('address','').strip()[:255],request.form.get('country','').strip()[:100]]
            cur.execute(f"UPDATE {table} SET {fields} WHERE {key}=%s", (*params,session['user_id']))
            mysql.connection.commit()
            flash('Profile updated successfully!','success')
            return redirect(url_for(endpoint))
        columns = 'fname,lname,email,phoneNumber,city' + (',address,country' if publisher else '')
        cur.execute(f"SELECT {columns} FROM {table} WHERE {key}=%s",(session['user_id'],))
        row = cur.fetchone()
        if not row:
            return redirect(url_for('auth.login'))
        names = ['fname','lname','email','phone','city'] + (['address','country'] if publisher else [])
        return render_template('editpublisherprofile.html' if publisher else 'editprofile.html', **dict(zip(names,row)))
    except Exception:
        handled_failure()
        mysql.connection.rollback()
        flash('Unable to load or update profile.','danger')
        return redirect(url_for(endpoint))
    finally:
        cur.close()


@views.context_processor
def inject_settings():
    settings = {'global_font_size': '16px', 'notifications': 1, 'dark_theme': 0} 
    if 'user_id' in session and 'role' in session:
        try:
            conn = mysql.connection
            cursor = conn.cursor(MySQLdb.cursors.DictCursor)
            # Determine which column to query based on user role
            role = session['role']
            user_id = session['user_id']
            
            if role == 'seeker':
                cursor.execute("""
                    SELECT font_size, notifications, dark_theme FROM user_settings 
                    WHERE seeker_id = %s
                """, (user_id,))
            elif role == 'publisher':
                cursor.execute("""
                    SELECT font_size, notifications, dark_theme FROM user_settings 
                    WHERE publisher_id = %s
                """, (user_id,))
            
            result = cursor.fetchone()
            if result:
                settings['global_font_size'] = result.get('font_size', '16px')
                settings['notifications'] = result.get('notifications', 1)
                settings['dark_theme'] = result.get('dark_theme', 0)
            cursor.close()
        except Exception as e:
            handled_failure()
            pass  # Do not expose database errors.
            if 'cursor' in locals():
                cursor.close()
    return settings
            

@views.route('/update_settings', methods=['POST'])
def update_settings():
    # TODO: Implement settings update logic
    pass


@views.route('/postjobs', methods=['GET', 'POST'])
def postjobs():
    if not session.get('user_id') or session.get('role') != 'publisher':
        return redirect(url_for('auth.login'))
    conn = mysql.connection
    cursor = conn.cursor(MySQLdb.cursors.DictCursor)
    try:
        if request.method == 'POST':
            try:
                title, description, city, salary, status, features = read_job_form(request.form)
            except ValueError:
                flash('Please enter valid job details and accommodations.', 'warning')
                return redirect(url_for('views.postjobs'))
            cursor.execute("""INSERT INTO job (postingdate,salary,city,status,jobtitle,jobdescription,publisherid,disability_type)
                              VALUES (CURDATE(),%s,%s,%s,%s,%s,%s,'Open to all')""",
                           (salary,city,status,title,description,session['user_id']))
            replace_features(cursor, cursor.lastrowid, features)
            conn.commit()
            flash('Job posted successfully!', 'success')
            return redirect(url_for('views.postjobs'))

        cursor.execute(f"""SELECT jobID AS jobID, jobtitle AS jobtitle, city AS city,
                          salary AS salary, postingdate AS postingdate, status AS status, {SELECT_CODES}, {hidden_flag()}
                          FROM job WHERE publisherID=%s ORDER BY postingdate DESC""", (session['user_id'],))
        jobs = cursor.fetchall()
        for job in jobs:
            job['postingdate'] = job['postingdate'].strftime('%b %d, %Y')
            job['salary'] = f"{job['salary']:,.0f} USD"
        return render_template('PostJobs.html', jobs=jobs, selected_features=[])
    except Exception:
        handled_failure()
        conn.rollback()
        flash('Unable to load or save jobs. Check that the accommodations database migration is installed.', 'danger')
        return render_template('PostJobs.html', jobs=[], selected_features=[])
    finally:
        cursor.close()


def read_job_form(form):
    title = form.get('jobTitle', '').strip()
    description = form.get('jobDescription', '').strip()
    city = form.get('city', '').strip()
    status = form.get('status', '')
    salary = int(form.get('salary', ''))
    if not title or not description or not city or len(title)>255 or len(city)>255 or not 0<=salary<=1000000:
        raise ValueError('Invalid job details')
    if status not in ('Open','Closed','In Progress'):
        raise ValueError('Invalid status')
    return title, description, city, salary, status, select_features(form.getlist('accommodations'))



@views.route('/delete_job', methods=['POST'])
def delete_job():
    if 'user_id' not in session or session.get('role') != 'publisher':
        flash("Unauthorized action", 'danger')
        return redirect(url_for('auth.login'))

    try:
        job_id = positive_id(request.form.get('job_id'))
    except ValueError:
        flash('Invalid job.', 'warning')
        return redirect(url_for('views.postjobs'))

    conn = None
    cursor = None
    try:
        conn = mysql.connection
        cursor = conn.cursor()
        cursor.execute("DELETE FROM job WHERE jobID = %s AND publisherid = %s",
                       (job_id, session['user_id']))
        if cursor.rowcount != 1:
            conn.rollback()
            flash('Job not found or you do not have permission.', 'warning')
        else:
            conn.commit()
            flash('Job deleted successfully', 'success')
    except Exception:
        handled_failure()
        if conn is not None:
            conn.rollback()
        flash('Unable to delete job.', 'danger')
    finally:
        if cursor is not None:
            cursor.close()

    return redirect(url_for('views.postjobs'))



@views.route('/apply_job', methods=['POST'])
def apply_job():
    if not session.get('user_id') or session.get('role') != 'seeker':
        return redirect(url_for('auth.login'))
    cur = mysql.connection.cursor()
    try:
        job_id,seeker_id = request.form.get('job_id'),session['user_id']
        cur.execute(f"SELECT publisherID FROM job WHERE jobID=%s AND status='Open' AND {public_visibility()} FOR UPDATE",(job_id,))
        row = cur.fetchone()
        if not row:
            mysql.connection.rollback()
            flash('This job is no longer available.','warning')
            return redirect(url_for('views.public_jobs'))
        cur.execute("SELECT 1 FROM applyto WHERE seekerID=%s AND jobID=%s",(seeker_id,job_id))
        if cur.fetchone():
            mysql.connection.rollback()
            flash('You have already applied to this job','warning')
            return redirect(url_for('views.seekerdashboard'))
        cur.execute("INSERT INTO applyto (seekerID,jobID,applytodate) VALUES (%s,%s,CURDATE())",(seeker_id,job_id))
        cur.execute("SELECT notifications FROM user_settings WHERE publisher_id=%s",(row[0],))
        pref = cur.fetchone()
        if not pref or pref[0]:
            cur.execute("""INSERT INTO notifications (sender_id,receiver_id,job_id,message,status,type)
                        VALUES (%s,%s,%s,%s,'unread','application')""",(seeker_id,row[0],job_id,'A new application was submitted.'))
        mysql.connection.commit()
        flash('Application submitted successfully!','success')
    except Exception:
        handled_failure()
        mysql.connection.rollback()
        flash('Unable to submit application. Please try again.','danger')
    finally:
        cur.close()
    return redirect(url_for('views.seekerdashboard'))


@views.route('/edit_job/<int:job_id>', methods=['GET', 'POST'])
def edit_job(job_id):
    if not session.get('user_id') or session.get('role') != 'publisher':
        return redirect(url_for('auth.login'))
    conn = mysql.connection
    cursor = conn.cursor(MySQLdb.cursors.DictCursor)
    try:
        query = f"""SELECT job.*, {SELECT_CODES} FROM job WHERE jobID=%s AND publisherid=%s"""
        if request.method == 'POST':
            query += " FOR UPDATE"
        cursor.execute(query, (job_id,session['user_id']))
        job = cursor.fetchone()
        if not job:
            flash('Job not found or you do not have permission.', 'warning')
            return redirect(url_for('views.postjobs'))
        if request.method == 'POST':
            try:
                title, description, city, salary, status, features = read_job_form(request.form)
            except ValueError:
                conn.rollback()
                flash('Please enter valid job details and accommodations.', 'warning')
                return redirect(url_for('views.edit_job',job_id=job_id))
            cursor.execute("""UPDATE job SET jobtitle=%s, jobdescription=%s, city=%s, salary=%s, status=%s,
                              disability_type='Open to all' WHERE jobID=%s AND publisherid=%s""",
                           (title,description,city,salary,status,job_id,session['user_id']))
            replace_features(cursor, job_id, features)
            conn.commit()
            flash('Job updated successfully!', 'success')
            return redirect(url_for('views.publisher_dashboard'))
        job_lower = {key.lower():value for key,value in job.items()}
        return render_template('editjob.html', job=job_lower,
                               selected_features=(job_lower.get('accommodation_codes') or '').split(','))
    except Exception:
        handled_failure()
        conn.rollback()
        flash('Unable to load or update this job. Check the database migration.', 'danger')
        return redirect(url_for('views.postjobs'))
    finally:
        cursor.close()



@views.route('/publisherprofile')
def publisher_profile():
    return account_profile('publisher')


@views.route('/editpublisherprofile', methods=['GET', 'POST'])
def edit_publisher_profile():
    return edit_account_profile('publisher')

