from .observability import handled_failure
from flask import Blueprint, render_template, request, redirect, url_for, flash, session, current_app, abort
from . import mysql
from .security import valid_token, digest, new_account_session, activate_session, clear_session, revoke_current, origin
from urllib.parse import urlsplit
import ssl
import re
import secrets
from datetime import datetime, timedelta
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
import smtplib
from werkzeug.security import generate_password_hash, check_password_hash

auth = Blueprint('auth', __name__)

def is_strong_password(password):
    # Password must be at least 8 characters, include uppercase, lowercase, number, and special character
    if not isinstance(password, str) or not 8 <= len(password) <= 256:
        return False
    if not re.search(r'[A-Z]', password):
        return False
    if not re.search(r'[a-z]', password):
        return False
    if not re.search(r'[0-9]', password):
        return False
    if not re.search(r'[!@#$%^&*(),.?":{}|<>]', password):
        return False
    return True

# New route: forgot-password
@auth.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    return redirect(url_for('auth.forget_password'))


@auth.route('/verify', methods=['GET', 'POST'])
def verify_otp():
    return redirect(url_for('auth.forget_password'))


@auth.route('/reset-password-otp', methods=['GET', 'POST'])
def reset_password_otp():
    return redirect(url_for('auth.forget_password'))


# Existing password hashes remain valid.
DUMMY_HASH = generate_password_hash(secrets.token_urlsafe(32))
ACCOUNTS = {"seeker":("jobseeker","seekerID","views.seekerdashboard"),
            "publisher":("jobpublisher","publisherID","views.publisher_dashboard")}

def email_value(value):
    value = (value or "").strip().lower()
    return value if len(value)<=255 and re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",value) else ""

def account_rows(cursor,email,with_password=False,lock=False):
    rows=[]
    for role,(table,key,_) in ACCOUNTS.items():
        columns=f"{key},fname,password" if with_password else key
        cursor.execute(f"SELECT {columns} FROM {table} WHERE email=%s"+(" FOR UPDATE" if lock else ""),(email,))
        row=cursor.fetchone()
        if row: rows.append((role,row))
    return rows

@auth.route('/login', methods=['GET','POST'])
def login():
    if session.get("role")=="admin": return redirect(url_for("admin.dashboard"))
    if request.method=="GET": return render_template("login.html")
    email=email_value(request.form.get("email"))
    password=request.form.get("password","")
    if not 1 <= len(password) <= 256:
        flash("Invalid email or password.","danger")
        return redirect(url_for("auth.login"))
    cur=None
    try:
        conn=mysql.connection;cur=conn.cursor()
        rows=account_rows(cur,email,with_password=True)
        if len(rows)==1:
            role,row=rows[0]
            if role=="seeker":
                seeker_password=row[2]
                checked=check_password_hash(seeker_password, password)
            else:
                publisher_password=row[2]
                checked=check_password_hash(publisher_password, password)
            if checked:
                revoke_current(cur)
                token=new_account_session(cur,role,row[0])
                conn.commit()
                activate_session(role,row[0],token)
                flash("Login successful!","success")
                return redirect(url_for(ACCOUNTS[role][2]))
        else:
            check_password_hash(DUMMY_HASH,password)
        conn.rollback()
        flash("Invalid email or password.","danger")
    except Exception:
        handled_failure()
        if cur is not None: mysql.connection.rollback()
        flash("Unable to sign in. Please try again.","danger")
    finally:
        if cur is not None: cur.close()
    return redirect(url_for("auth.login"))

@auth.route('/logout', methods=['POST'])
def logout():
    if session.get("role")=="admin": return redirect(url_for("admin.dashboard"))
    cur=None
    try:
        if valid_token(session.get("account_session")):
            cur=mysql.connection.cursor()
            revoke_current(cur)
            mysql.connection.commit()
    except Exception:
        handled_failure()
        if cur is not None: mysql.connection.rollback()
        abort(503)
    finally:
        if cur is not None: cur.close()
    clear_session()
    return redirect(url_for("auth.login"))

@auth.route('/signup', methods=['GET','POST'])
def signup():
    if session.get("role")=="admin": return redirect(url_for("admin.dashboard"))
    if session.get("user_id") and session.get("role") in ACCOUNTS:
        return redirect(url_for(ACCOUNTS[session["role"]][2]))
    if request.method=="GET": return render_template("signup.html")
    role=request.form.get("role")
    first=request.form.get("firstName","").strip()
    last=request.form.get("lastName","").strip()
    email=email_value(request.form.get("email"))
    password=request.form.get("password","")
    if role not in ACCOUNTS or not email or not 1<=len(first)<=50 or not 1<=len(last)<=50 or not is_strong_password(password) or password!=request.form.get("repeatPassword"):
        flash("Enter valid account details and matching strong passwords.","danger")
        return redirect(url_for("auth.signup"))
    cur=None
    try:
        conn=mysql.connection;cur=conn.cursor()
        if account_rows(cur,email):
            conn.rollback()
            flash("Unable to register with these details. Try signing in.","danger")
            return redirect(url_for("auth.signup"))
        token=secrets.token_urlsafe(32)
        cur.execute("DELETE FROM pending_registrations WHERE expires_at<=UTC_TIMESTAMP()")
        if valid_token(session.get("pending_signup")):
            cur.execute("DELETE FROM pending_registrations WHERE token_digest=%s",(digest(session["pending_signup"]),))
        cur.execute("INSERT INTO pending_registrations (token_digest,role,fname,lname,email,password_hash,expires_at) VALUES (%s,%s,%s,%s,%s,%s,DATE_ADD(UTC_TIMESTAMP(),INTERVAL 15 MINUTE))",(digest(token),role,first,last,email,generate_password_hash(password)))
        conn.commit()
        clear_session()
        session["pending_signup"]=token
        return redirect(url_for("auth.seeker_info" if role=="seeker" else "auth.publisher_info"))
    except Exception:
        handled_failure()
        if cur is not None: mysql.connection.rollback()
        flash("Unable to start registration. Please try again.","danger")
        return redirect(url_for("auth.signup"))
    finally:
        if cur is not None: cur.close()

def complete_registration(role):
    template="seekerinfo.html" if role=="seeker" else "publisherinfo.html"
    if request.method=="GET": return render_template(template)
    if session.get("user_id") or session.get("role")=="admin": abort(403)
    token=session.get("pending_signup")
    if not valid_token(token):
        flash("Registration expired. Start again.","warning")
        return redirect(url_for("auth.signup"))
    phone=request.form.get("phone","").strip()
    city=request.form.get("city","").strip()
    country=request.form.get("country","").strip() or None
    address=(request.form.get("address","").strip() or None) if role=="publisher" else None
    if not phone or len(phone)>15 or not city or len(city)>255 or (country and len(country)>100) or (address and len(address)>255):
        flash("Enter valid profile details.","warning")
        return render_template(template),400
    cur=None
    try:
        conn=mysql.connection;cur=conn.cursor()
        cur.execute("SELECT fname,lname,email,password_hash FROM pending_registrations WHERE token_digest=%s AND role=%s AND expires_at>UTC_TIMESTAMP() FOR UPDATE",(digest(token),role))
        row=cur.fetchone()
        if not row or account_rows(cur,row[2],lock=True):
            conn.rollback()
            session.pop("pending_signup",None)
            flash("Registration expired or account unavailable. Start again.","warning")
            return redirect(url_for("auth.signup"))
        table,key,endpoint=ACCOUNTS[role]
        cur.execute(f"INSERT INTO {table} (fname,lname,email,password,phoneNumber,city,country,address) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",(*row,phone,city,country,address))
        user_id=cur.lastrowid
        cur.execute("DELETE FROM pending_registrations WHERE token_digest=%s",(digest(token),))
        user_token=new_account_session(cur,role,user_id)
        conn.commit()
        activate_session(role,user_id,user_token)
        flash("Registration successful!","success")
        return redirect(url_for(endpoint))
    except Exception:
        handled_failure()
        if cur is not None: mysql.connection.rollback()
        flash("Unable to complete registration. Check your details.","danger")
        return render_template(template),400
    finally:
        if cur is not None: cur.close()

@auth.route('/seekerinfo', methods=['GET','POST'])
def seeker_info():
    return complete_registration("seeker")

@auth.route('/publisherinfo', methods=['GET','POST'])
def publisher_info():
    return complete_registration("publisher")

def reset_origin():
    base=current_app.config.get("PUBLIC_BASE_URL","").rstrip("/")
    try:
        parts=urlsplit(base)
        if origin(base) and parts.scheme=="https" and not parts.path and not parts.query and not parts.fragment:
            return base
    except ValueError:
        pass
    return None

@auth.route('/forget_password',methods=['GET','POST'])
def forget_password():
    if request.method=="GET": return render_template("forget_password.html")
    email=email_value(request.form.get("email"))
    base=reset_origin()
    cur=None
    try:
        if base and email and os.getenv("GMAIL_USERNAME") and os.getenv("GMAIL_PASSWORD"):
            conn=mysql.connection;cur=conn.cursor()
            if len(account_rows(cur,email,lock=True))==1:
                token=secrets.token_urlsafe(32)
                cur.execute("DELETE FROM password_resets WHERE email=%s OR expires_at<=UTC_TIMESTAMP()",(email,))
                cur.execute("INSERT INTO password_resets (email,token,expires_at) VALUES (%s,%s,DATE_ADD(UTC_TIMESTAMP(),INTERVAL 30 MINUTE))",(email,digest(token)))
                conn.commit()
                send_password_reset_email(email,base+url_for("auth.reset_password_token",token=token))
            else:conn.rollback()
    except Exception:
        handled_failure()
        if cur is not None: mysql.connection.rollback()
    finally:
        if cur is not None: cur.close()
    flash("If an eligible account exists and email delivery is configured, a reset link will be sent.","success")
    return redirect(url_for("auth.login"))

@auth.route('/reset_password/<token>',methods=['GET','POST'])
def reset_password_token(token):
    if not valid_token(token):
        flash("Invalid or expired reset link.","danger")
        return redirect(url_for("auth.login"))
    cur=None
    try:
        conn=mysql.connection;cur=conn.cursor()
        query="SELECT email FROM password_resets WHERE token=%s AND expires_at>UTC_TIMESTAMP()"
        cur.execute(query+(" FOR UPDATE" if request.method=="POST" else ""),(digest(token),))
        row=cur.fetchone()
        if not row:
            conn.rollback()
            flash("Invalid or expired reset link.","danger")
            return redirect(url_for("auth.login"))
        if request.method=="GET":
            return render_template("reset_password.html",token=token)
        password=request.form.get("password","")
        if not is_strong_password(password) or password!=request.form.get("repeatPassword"):
            conn.rollback()
            flash("Enter matching strong passwords.","danger")
            return redirect(url_for("auth.reset_password_token",token=token))
        accounts=account_rows(cur,row[0],lock=True)
        if len(accounts)!=1:
            conn.rollback()
            flash("Invalid or expired reset link.","danger")
            return redirect(url_for("auth.login"))
        role,account=accounts[0]
        table,key,_=ACCOUNTS[role]
        cur.execute(f"UPDATE {table} SET password=%s WHERE {key}=%s",(generate_password_hash(password),account[0]))
        cur.execute("DELETE FROM password_resets WHERE email=%s",(row[0],))
        cur.execute("DELETE FROM account_sessions WHERE role=%s AND user_id=%s",(role,account[0]))
        conn.commit()
        clear_session()
        flash("Password reset successful. Please sign in.","success")
        return redirect(url_for("auth.login"))
    except Exception:
        handled_failure()
        if cur is not None: mysql.connection.rollback()
        flash("Unable to reset password. Please try again.","danger")
        return redirect(url_for("auth.login"))
    finally:
        if cur is not None: cur.close()


import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText


def send_password_reset_email(to_email, reset_link):
    # Configure your SMTP server details here using environment variables for security
    smtp_server = 'smtp.gmail.com'
    smtp_port = 587
    smtp_username = os.getenv('GMAIL_USERNAME')
    smtp_password = os.getenv('GMAIL_PASSWORD')

    if not smtp_username or not smtp_password:
        print("GMAIL_USERNAME and GMAIL_PASSWORD environment variables must be set")
        return False

    msg = MIMEMultipart()
    msg['From'] = smtp_username
    msg['To'] = to_email
    msg['Subject'] = 'Password Reset Request'

    body = f"Please click the following link to reset your password:\n\n{reset_link}\n\nIf you did not request this, please ignore this email."
    msg.attach(MIMEText(body, 'plain'))

    try:
        server = smtplib.SMTP(smtp_server, smtp_port, timeout=10)
        server.starttls(context=ssl.create_default_context())
        server.login(smtp_username, smtp_password)
        server.send_message(msg)
        server.quit()
        return True
    except Exception:
        handled_failure()
        return False
