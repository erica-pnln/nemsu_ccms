from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify, send_file, make_response
from datetime import datetime
from flask_mysqldb import MySQL
from datetime import datetime, timedelta
import os
import secrets
import hashlib
import smtplib
import ssl
from email.mime.text import MIMEText
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import json
import urllib.request
import urllib.error
import re
import mimetypes
from spellchecker import SpellChecker
from io import BytesIO
import pandas as pd

try:
    from dotenv import load_dotenv

    _APP_ROOT = os.path.dirname(os.path.abspath(__file__))
    load_dotenv(os.path.join(_APP_ROOT, '.env'))
except ImportError:
    pass

from authlib.integrations.flask_client import OAuth

app = Flask(__name__)
app.secret_key = 'nemsu_ccms_secret_key_2024'

# Cap in-memory chat history load for very large threads (reduces lag).
STUDENT_CHAT_MESSAGE_LIMIT = 400


@app.after_request
def add_header(response):
    # Allow browser caching for static assets; keep dynamic pages fresh.
    path = (getattr(request, 'path', None) or '') or ''
    if path.startswith('/static/'):
        response.headers.setdefault('Cache-Control', 'public, max-age=86400')
        return response
    response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, post-check=0, pre-check=0, max-age=0'
    response.headers['Pragma'] = 'no-cache'
    response.headers['Expires'] = '-1'
    return response


app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = 'erica2123'
app.config['MYSQL_DB'] = 'nemsu_ccms'
app.config['MYSQL_CURSORCLASS'] = 'DictCursor'

app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'pdf'}
CHAT_ALLOWED_EXTENSIONS = {
    'png', 'jpg', 'jpeg', 'gif', 'webp', 'pdf', 'doc', 'docx',
    'xls', 'xlsx', 'ppt', 'pptx', 'txt', 'csv'
}
PROFILE_PHOTO_ALLOWED = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
PROFILE_PHOTO_MAX_BYTES = 5 * 1024 * 1024

mysql = MySQL(app)

# --- Google OAuth + NEMSU email + OTP ---
oauth = OAuth(app)
GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '').strip()
GOOGLE_CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '').strip()
NEMSU_EMAIL_DOMAIN = os.environ.get('NEMSU_EMAIL_DOMAIN', 'nemsu.edu.ph').strip().lower()

OAUTH_OTP_TTL_SECONDS = int(os.environ.get('OAUTH_OTP_TTL_SECONDS', '300'))  # 5 minutes
OAUTH_OTP_MAX_ATTEMPTS = int(os.environ.get('OAUTH_OTP_MAX_ATTEMPTS', '5'))

# Registration email OTP (email-first registration)
REG_OTP_TTL_SECONDS = int(os.environ.get('REG_OTP_TTL_SECONDS', '300'))  # 5 minutes
REG_OTP_MAX_ATTEMPTS = int(os.environ.get('REG_OTP_MAX_ATTEMPTS', '5'))
REG_OTP_RESEND_SECONDS = int(os.environ.get('REG_OTP_RESEND_SECONDS', '60'))

OLLAMA_API_URL = os.environ.get('OLLAMA_API_URL', 'http://127.0.0.1:11434/api/generate').strip()
OLLAMA_MODEL = os.environ.get('OLLAMA_MODEL', 'tinyllama').strip()

google = oauth.register(
    name='google',
    client_id=GOOGLE_CLIENT_ID or None,
    client_secret=GOOGLE_CLIENT_SECRET or None,
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'},
)


def _normalize_email(email: str) -> str:
    return (email or '').strip().lower()


def is_allowed_nemsu_email(email: str) -> bool:
    e = _normalize_email(email)
    if e.count('@') != 1:
        return False
    _, domain = e.split('@', 1)
    if not domain:
        return False
    allowed = NEMSU_EMAIL_DOMAIN
    return domain == allowed or domain.endswith('.' + allowed)


def _otp_hash(code: str) -> str:
    raw = f'{code}:{app.secret_key}:oauth_otp'.encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def _mail_password() -> str:
    # App passwords are often pasted with spaces: "xxxx xxxx xxxx xxxx"
    return (os.environ.get('MAIL_PASSWORD') or '').replace(' ', '').strip()


def mail_is_configured() -> bool:
    server = (os.environ.get('MAIL_SERVER') or '').strip()
    user = (os.environ.get('MAIL_USERNAME') or '').strip()
    sender = (os.environ.get('MAIL_DEFAULT_SENDER') or user).strip()
    pwd = _mail_password()
    return bool(server and user and sender and pwd)


def send_otp_email(to_addr: str, otp_code: str) -> None:
    mail_server = (os.environ.get('MAIL_SERVER') or '').strip()
    mail_port = int(os.environ.get('MAIL_PORT', '587'))
    use_tls = (os.environ.get('MAIL_USE_TLS', 'true').lower() in ('1', 'true', 'yes'))
    use_ssl = (os.environ.get('MAIL_USE_SSL', '').lower() in ('1', 'true', 'yes')) or mail_port == 465
    mail_username = (os.environ.get('MAIL_USERNAME') or '').strip()
    mail_password = _mail_password()
    sender = (os.environ.get('MAIL_DEFAULT_SENDER') or mail_username).strip()

    if not mail_server or not sender or not mail_username or not mail_password:
        raise RuntimeError('MAIL_SERVER / MAIL_USERNAME / MAIL_PASSWORD / MAIL_DEFAULT_SENDER must be set')

    subject = 'NEMSU CCMS OTP Code'

    body = f"""
<b>NORTH EASTERN MINDANAO STATE UNIVERSITY</b><br>
Complaint and Concern Management System (NEMSU CCMS)<br><br>

A confidential reporting platform for students to voice concerns and share personal experiences within the North Eastern Mindanao State University (NEMSU) Tandag Main Campus, ensuring a safer and more supportive campus environment for all.<br><br>

You have requested a One-Time Password (OTP) to proceed with your transaction.<br><br>

<div style="font-size: 28px; font-weight: bold; text-align: center; letter-spacing: 3px;">
    {otp_code}
</div><br>

This OTP is valid for <b>5 minutes</b>. Please do not share this code with anyone for security reasons.<br><br>

If you did not request this code, you may safely ignore this email.<br><br>

Thank you.<br>
NEMSU CCMS Team
"""
    msg = MIMEText(body, 'html', 'utf-8')
    msg['Subject'] = subject
    msg['From'] = sender
    msg['To'] = to_addr

    context = ssl.create_default_context()
    if use_ssl:
        with smtplib.SMTP_SSL(mail_server, mail_port, timeout=45, context=context) as smtp:
            smtp.login(mail_username, mail_password)
            smtp.sendmail(sender, [to_addr], msg.as_string())
    else:
        with smtplib.SMTP(mail_server, mail_port, timeout=45) as smtp:
            smtp.ehlo()
            if use_tls:
                smtp.starttls(context=context)
                smtp.ehlo()
            smtp.login(mail_username, mail_password)
            smtp.sendmail(sender, [to_addr], msg.as_string())


def _clear_oauth_otp():
    for k in (
            'oauth_pending_email',
            'oauth_profile',
            'oauth_otp_hash',
            'oauth_otp_expires',
            'oauth_otp_attempts',
    ):
        session.pop(k, None)


def _clear_registration_otp():
    for k in (
            'student_reg_verified_email',
            'reg_pending_email',
            'reg_otp_hash',
            'reg_otp_expires',
            'reg_otp_attempts',
            'reg_otp_last_sent',
    ):
        session.pop(k, None)


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def allowed_chat_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in CHAT_ALLOWED_EXTENSIONS


def allowed_profile_photo(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in PROFILE_PHOTO_ALLOWED


def normalize_student_full_name_storage(value):
    """Collapse internal whitespace and uppercase — OAuth, DB migration, and display sync."""
    return ' '.join((value or '').split()).upper()


def validate_student_full_name_for_registration(raw):
    """
    Registration: the name must already be typed in all capitals (no lowercase letters).
    Returns (ok, error_message_or_None, normalized_value_or_None).
    """
    s = ' '.join((raw or '').split())
    if not s:
        return False, 'Full name is required.', None
    if any(ch.islower() for ch in s):
        return False, (
            'Full name must be entered using CAPITAL LETTERS only. '
            'Lowercase or mixed-case names are not accepted. Example: JUAN MIGUEL DELA CRUZ'
        ), None
    return True, None, s


def ensure_user_profile_photo_column():
    """Add profile_photo_path to users if missing."""
    cur = mysql.connection.cursor()
    try:
        cur.execute("SHOW COLUMNS FROM users LIKE 'profile_photo_path'")
        if cur.fetchone():
            return False
        cur.execute("ALTER TABLE users ADD COLUMN profile_photo_path VARCHAR(255) NULL")
        mysql.connection.commit()
        return True
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('Failed to ensure profile_photo_path on users')
        return False
    finally:
        cur.close()


def student_profile_photo_url(profile_photo_path):
    p = (profile_photo_path or '').strip()
    if not p or not p.startswith('profile_photos/'):
        return ''
    return url_for('static', filename=f'uploads/{p}')


# ──────────────────────────────────────────────────────────────────
# Academic Calendar / Enrollment History (Phase 1)
# ──────────────────────────────────────────────────────────────────

def ensure_academic_calendar_table():
    """Create the academic_calendar table if it doesn't exist."""
    cur = mysql.connection.cursor()
    try:
        cur.execute("SHOW TABLES LIKE 'academic_calendar'")
        if cur.fetchone():
            return False
        cur.execute("""
            CREATE TABLE academic_calendar (
                id INT AUTO_INCREMENT PRIMARY KEY,
                academic_year VARCHAR(20) NOT NULL,
                semester VARCHAR(30) NOT NULL,
                semester_start DATE NOT NULL,
                semester_end DATE NOT NULL,
                update_window_start DATE NULL,
                update_window_end DATE NULL,
                is_active TINYINT(1) NOT NULL DEFAULT 0,
                notifications_enabled TINYINT(1) NOT NULL DEFAULT 1,
                created_by INT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
                    ON UPDATE CURRENT_TIMESTAMP
            )
        """)
        mysql.connection.commit()
        app.logger.info("Created academic_calendar table")
        return True
    except Exception:
        mysql.connection.rollback()
        app.logger.exception("Failed to ensure academic_calendar table")
        return False
    finally:
        cur.close()


def ensure_student_academic_history_table():
    """Create the student_academic_history table if it doesn't exist.

    Stores a snapshot of a student's PREVIOUS academic info every time
    they update their course/year level, so historical records are
    never overwritten.
    """
    cur = mysql.connection.cursor()
    try:
        cur.execute("SHOW TABLES LIKE 'student_academic_history'")
        if cur.fetchone():
            return False
        cur.execute("""
            CREATE TABLE student_academic_history (
                id INT AUTO_INCREMENT PRIMARY KEY,
                student_id INT NOT NULL,
                course VARCHAR(100) NOT NULL,
                year_level VARCHAR(20) NOT NULL,
                academic_year VARCHAR(20) NULL,
                semester VARCHAR(30) NULL,
                status VARCHAR(30) NULL,
                recorded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                CONSTRAINT fk_sah_student
                    FOREIGN KEY (student_id) REFERENCES users(id)
                    ON DELETE CASCADE
            )
        """)
        mysql.connection.commit()
        app.logger.info("Created student_academic_history table")
        return True
    except Exception:
        mysql.connection.rollback()
        app.logger.exception("Failed to ensure student_academic_history table")
        return False
    finally:
        cur.close()


def ensure_complaint_snapshot_columns():
    """Add academic-info snapshot columns to complaints if missing.

    These columns permanently record the student's course / year level /
    semester / academic year at the moment the complaint was filed, so
    later profile updates never change historical complaint records.
    """
    cur = mysql.connection.cursor()
    try:
        cur.execute("SHOW COLUMNS FROM complaints LIKE 'course_at_filing'")
        if cur.fetchone():
            return False
        cur.execute("""
            ALTER TABLE complaints
                ADD COLUMN course_at_filing VARCHAR(100) NULL,
                ADD COLUMN year_level_at_filing VARCHAR(20) NULL,
                ADD COLUMN semester_at_filing VARCHAR(30) NULL,
                ADD COLUMN academic_year_at_filing VARCHAR(20) NULL
        """)
        mysql.connection.commit()
        app.logger.info("Added academic snapshot columns to complaints")
        return True
    except Exception:
        mysql.connection.rollback()
        app.logger.exception("Failed to ensure complaint snapshot columns")
        return False
    finally:
        cur.close()


def ensure_academic_period_tracking_column():
    """Add a column to users tracking which academic_calendar period
    the student last confirmed/updated their info for, so we know
    when to prompt them again."""
    cur = mysql.connection.cursor()
    try:
        cur.execute("SHOW COLUMNS FROM users LIKE 'last_confirmed_period_id'")
        if cur.fetchone():
            return False
        cur.execute("ALTER TABLE users ADD COLUMN last_confirmed_period_id INT NULL")
        mysql.connection.commit()
        app.logger.info("Added last_confirmed_period_id to users")
        return True
    except Exception:
        mysql.connection.rollback()
        app.logger.exception("Failed to ensure last_confirmed_period_id on users")
        return False
    finally:
        cur.close()


def get_active_academic_period():
    """Return the dict row for the currently active academic_calendar
    period, or None if none is marked active."""
    cur = mysql.connection.cursor()
    try:
        cur.execute("SELECT * FROM academic_calendar WHERE is_active = 1 ORDER BY id DESC LIMIT 1")
        return cur.fetchone()
    finally:
        cur.close()


def _remove_profile_photo_file(rel_path):
    p = (rel_path or '').strip()
    if not p.startswith('profile_photos/') or '..' in p.replace('\\', '/'):
        return
    abs_path = os.path.normpath(os.path.join(app.config['UPLOAD_FOLDER'], *p.split('/')))
    base = os.path.normpath(os.path.abspath(app.config['UPLOAD_FOLDER']))
    if not abs_path.startswith(base):
        return
    try:
        if os.path.isfile(abs_path):
            os.remove(abs_path)
    except OSError:
        app.logger.exception('Could not remove old profile photo')


def save_student_profile_photo(file_storage, user_id):
    """
    Save under static/uploads/profile_photos/.
    Returns (relative_path, None) on success, or (None, error_message) on failure.
    """
    if not file_storage or not file_storage.filename:
        return None, None
    if not allowed_profile_photo(file_storage.filename):
        return None, 'Please upload a JPG, PNG, GIF, or WEBP image only.'
    ext = file_storage.filename.rsplit('.', 1)[1].lower()
    stamped = f"{user_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{secrets.token_hex(4)}.{ext}"
    rel = f"profile_photos/{stamped}"
    out_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'profile_photos')
    os.makedirs(out_dir, exist_ok=True)
    abs_path = os.path.join(out_dir, stamped)
    try:
        file_storage.save(abs_path)
    except Exception:
        app.logger.exception('Profile photo save failed')
        return None, 'Could not save the image. Please try again.'
    try:
        size = os.path.getsize(abs_path)
    except OSError:
        return None, 'Could not read the uploaded file.'
    if size > PROFILE_PHOTO_MAX_BYTES:
        try:
            os.remove(abs_path)
        except OSError:
            pass
        return None, f'Image must be at most {PROFILE_PHOTO_MAX_BYTES // (1024 * 1024)} MB.'
    return rel, None


def migrate_student_full_names_to_uppercase():
    """Normalize all student full names in the database to uppercase."""
    cur = mysql.connection.cursor()
    try:
        cur.execute("SELECT id, full_name FROM users WHERE role = 'student'")
        rows = cur.fetchall()
        changed = 0
        for row in rows:
            old = (row.get('full_name') or '').strip()
            n = normalize_student_full_name_storage(row.get('full_name') or '')
            if not n or n == old:
                continue
            cur.execute("UPDATE users SET full_name = %s WHERE id = %s", (n, row['id']))
            changed += 1
        if changed:
            mysql.connection.commit()
            app.logger.info('Normalized full_name to uppercase for %s student row(s)', changed)
        else:
            mysql.connection.commit()
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('Student full_name migration failed')
    finally:
        cur.close()


def _unlink_static_upload_rel(rel_path):
    """Remove a file under UPLOAD_FOLDER given a relative path (e.g. complaints filename or chat_attachments/...)."""
    if not rel_path:
        return
    rel = str(rel_path).replace('\\', '/').strip().lstrip('/')
    if not rel or '..' in rel:
        return
    base = os.path.abspath(app.config['UPLOAD_FOLDER'])
    full = os.path.abspath(os.path.join(base, *rel.split('/')))
    if not full.startswith(base) or not os.path.isfile(full):
        return
    try:
        os.remove(full)
    except OSError:
        app.logger.exception('Could not delete upload file %s', rel)


def find_student_user_id_strict(username, student_id, email):
    """Return user id if exactly one student matches username, student_id, and email (all required)."""
    cur = mysql.connection.cursor()
    try:
        cur.execute(
            """
            SELECT id FROM users
            WHERE role = 'student'
              AND username = %s
              AND student_id = %s
              AND LOWER(TRIM(email)) = %s
            LIMIT 2
            """,
            (username, student_id, _normalize_email(email)),
        )
        rows = cur.fetchall()
        if len(rows) == 1:
            return rows[0]['id']
        return None
    finally:
        cur.close()


def purge_student_account(user_id):
    """
    Delete a student account and dependent rows (complaints, messages, feedback, admin responses).
    Removes associated uploaded files when paths are under UPLOAD_FOLDER.
    """
    cur = mysql.connection.cursor()
    try:
        cur.execute(
            "SELECT id, profile_photo_path FROM users WHERE id = %s AND role = 'student' LIMIT 1",
            (user_id,),
        )
        urow = cur.fetchone()
        if not urow:
            return False, 'Student user not found.'

        cur.execute("SELECT id, photo_path FROM complaints WHERE student_id = %s", (user_id,))
        complaints = cur.fetchall()
        complaint_ids = [c['id'] for c in complaints if c.get('id') is not None]

        for c in complaints:
            if c.get('photo_path'):
                _unlink_static_upload_rel(c['photo_path'])

        if complaint_ids:
            ph = ','.join(['%s'] * len(complaint_ids))
            cur.execute(f"DELETE FROM admin_responses WHERE complaint_id IN ({ph})", tuple(complaint_ids))
            cur.execute(
                f"DELETE FROM feedback WHERE student_id = %s OR complaint_id IN ({ph})",
                (user_id, *complaint_ids),
            )
        else:
            cur.execute("DELETE FROM feedback WHERE student_id = %s", (user_id,))

        cur.execute(
            "SELECT attachment_path FROM messages WHERE sender_id = %s OR receiver_id = %s",
            (user_id, user_id),
        )
        for row in cur.fetchall():
            if row.get('attachment_path'):
                _unlink_static_upload_rel(row['attachment_path'])

        cur.execute("DELETE FROM messages WHERE sender_id = %s OR receiver_id = %s", (user_id, user_id))
        cur.execute("DELETE FROM complaints WHERE student_id = %s", (user_id,))

        if urow.get('profile_photo_path'):
            _remove_profile_photo_file(urow['profile_photo_path'])

        cur.execute("DELETE FROM users WHERE id = %s AND role = 'student'", (user_id,))
        mysql.connection.commit()
        return True, 'Student account and related records removed.'
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('purge_student_account failed for user_id=%s', user_id)
        return False, 'Database error while removing account.'
    finally:
        cur.close()


def ensure_announcements_and_notifications():
    """Create announcements and per-user dashboard notification cursors (idempotent)."""
    cur = mysql.connection.cursor()
    try:
        cur.execute("SHOW TABLES LIKE 'announcements'")
        if not cur.fetchone():
            cur.execute(
                """
                CREATE TABLE announcements (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    title VARCHAR(240) NOT NULL,
                    body TEXT NOT NULL,
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    admin_id INT NULL,
                    KEY idx_announcements_created (created_at)
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
        cur.execute("SHOW TABLES LIKE 'user_dashboard_notifications'")
        if not cur.fetchone():
            cur.execute(
                """
                CREATE TABLE user_dashboard_notifications (
                    user_id INT NOT NULL PRIMARY KEY,
                    complaint_activity_seen_at DATETIME NULL,
                    feedback_page_seen_at DATETIME NULL,
                    admin_feedback_seen_at DATETIME NULL,
                    admin_complaints_inbox_seen_at DATETIME NULL,
                    last_announcement_seen_id INT NOT NULL DEFAULT 0,
                    updated_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
                """
            )
        else:
            cur.execute(
                "SHOW COLUMNS FROM user_dashboard_notifications LIKE 'admin_complaints_inbox_seen_at'"
            )
            if not cur.fetchone():
                cur.execute(
                    "ALTER TABLE user_dashboard_notifications "
                    "ADD COLUMN admin_complaints_inbox_seen_at DATETIME NULL"
                )

            # Add message notification tracking columns
            cur.execute(
                "SHOW COLUMNS FROM user_dashboard_notifications LIKE 'student_messages_seen_at'"
            )
            if not cur.fetchone():
                cur.execute(
                    "ALTER TABLE user_dashboard_notifications "
                    "ADD COLUMN student_messages_seen_at DATETIME NULL"
                )

            cur.execute(
                "SHOW COLUMNS FROM user_dashboard_notifications LIKE 'admin_messages_seen_at'"
            )
            if not cur.fetchone():
                cur.execute(
                    "ALTER TABLE user_dashboard_notifications "
                    "ADD COLUMN admin_messages_seen_at DATETIME NULL"
                )
        mysql.connection.commit()
        return True
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('ensure_announcements_and_notifications failed')
        return False
    finally:
        cur.close()


def _notification_ensure_row(cur, user_id):
    cur.execute(
        "SELECT * FROM user_dashboard_notifications WHERE user_id = %s LIMIT 1",
        (user_id,),
    )
    row = cur.fetchone()
    if row:
        return row
    cur.execute(
        """
        INSERT INTO user_dashboard_notifications
        (user_id, complaint_activity_seen_at, feedback_page_seen_at, admin_feedback_seen_at,
         admin_complaints_inbox_seen_at, student_messages_seen_at, admin_messages_seen_at, last_announcement_seen_id)
        VALUES (%s, NULL, NULL, NULL, NULL, NULL, NULL, 0)
        """,
        (user_id,),
    )
    mysql.connection.commit()
    cur.execute(
        "SELECT * FROM user_dashboard_notifications WHERE user_id = %s LIMIT 1",
        (user_id,),
    )
    return cur.fetchone()


def touch_student_complaint_activity_seen(user_id):
    """Call when student views complaint list or complaint details."""
    ensure_announcements_and_notifications()
    cur = mysql.connection.cursor()
    try:
        _notification_ensure_row(cur, user_id)
        cur.execute(
            """
            UPDATE user_dashboard_notifications
            SET complaint_activity_seen_at = NOW()
            WHERE user_id = %s
            """,
            (user_id,),
        )
        mysql.connection.commit()
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('touch_student_complaint_activity_seen failed')
    finally:
        cur.close()


def touch_admin_feedback_seen(admin_user_id):
    ensure_announcements_and_notifications()
    cur = mysql.connection.cursor()
    try:
        _notification_ensure_row(cur, admin_user_id)
        cur.execute(
            """
            UPDATE user_dashboard_notifications
            SET admin_feedback_seen_at = NOW()
            WHERE user_id = %s
            """,
            (admin_user_id,),
        )
        mysql.connection.commit()
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('touch_admin_feedback_seen failed')
    finally:
        cur.close()


def mark_student_announcements_seen(user_id, max_id):
    ensure_announcements_and_notifications()
    cur = mysql.connection.cursor()
    try:
        _notification_ensure_row(cur, user_id)
        cur.execute(
            """
            UPDATE user_dashboard_notifications
            SET last_announcement_seen_id = GREATEST(last_announcement_seen_id, %s)
            WHERE user_id = %s
            """,
            (int(max_id or 0), user_id),
        )
        mysql.connection.commit()
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('mark_student_announcements_seen failed')
    finally:
        cur.close()


def touch_admin_complaints_inbox_seen(admin_user_id):
    """After admin reviews the complaints inbox, only complaints filed later count as 'new' for the badge."""
    ensure_announcements_and_notifications()
    cur = mysql.connection.cursor()
    try:
        _notification_ensure_row(cur, admin_user_id)
        cur.execute(
            """
            UPDATE user_dashboard_notifications
            SET admin_complaints_inbox_seen_at = NOW()
            WHERE user_id = %s
            """,
            (admin_user_id,),
        )
        mysql.connection.commit()
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('touch_admin_complaints_inbox_seen failed')
    finally:
        cur.close()


def touch_student_messages_seen(student_user_id):
    """Call when student views messages page."""
    ensure_announcements_and_notifications()
    cur = mysql.connection.cursor()
    try:
        _notification_ensure_row(cur, student_user_id)
        cur.execute(
            """
            UPDATE user_dashboard_notifications
            SET student_messages_seen_at = NOW()
            WHERE user_id = %s
            """,
            (student_user_id,),
        )
        mysql.connection.commit()
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('touch_student_messages_seen failed')
    finally:
        cur.close()


def touch_admin_messages_seen(admin_user_id):
    """Call when admin views messages page."""
    ensure_announcements_and_notifications()
    cur = mysql.connection.cursor()
    try:
        _notification_ensure_row(cur, admin_user_id)
        cur.execute(
            """
            UPDATE user_dashboard_notifications
            SET admin_messages_seen_at = NOW()
            WHERE user_id = %s
            """,
            (admin_user_id,),
        )
        mysql.connection.commit()
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('touch_admin_messages_seen failed')
    finally:
        cur.close()


def save_chat_attachment(file_storage, sender_id):
    if not file_storage or not file_storage.filename:
        return None, None, None

    original_name = secure_filename(file_storage.filename)
    if not original_name:
        return None, None, None
    if not allowed_chat_file(original_name):
        return None, None, None

    chat_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'chat_attachments')
    os.makedirs(chat_dir, exist_ok=True)

    stamped_name = f"{sender_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{secrets.token_hex(4)}_{original_name}"
    absolute_path = os.path.join(chat_dir, stamped_name)
    file_storage.save(absolute_path)

    mime_type = (file_storage.mimetype or mimetypes.guess_type(original_name)[
        0] or '').strip() or 'application/octet-stream'
    rel_path = f"chat_attachments/{stamped_name}"
    return rel_path, original_name, mime_type


def build_attachment_url(attachment_path):
    if not attachment_path:
        return ''
    return url_for('static', filename=f"uploads/{attachment_path}")


def enrich_message_payload(message_row):
    if not message_row:
        return message_row
    if message_row.get('created_at'):
        raw_dt = message_row['created_at']
        message_row['created_at'] = raw_dt.strftime('%b %d, %I:%M %p')
        message_row['created_at_iso'] = raw_dt.strftime('%Y-%m-%d %H:%M:%S')
    attachment_path = (message_row.get('attachment_path') or '').strip()
    message_row['attachment_url'] = build_attachment_url(attachment_path) if attachment_path else ''
    return message_row


def is_logged_in():
    return 'user_id' in session


def is_admin():
    return session.get('role') == 'admin'


def is_student():
    return session.get('role') == 'student'


def student_notification_counts(cur, user_id):
    """Badge counts for student Quick Actions (same DB cursor)."""
    ensure_announcements_and_notifications()
    _notification_ensure_row(cur, user_id)
    cur.execute(
        "SELECT * FROM user_dashboard_notifications WHERE user_id = %s LIMIT 1",
        (user_id,),
    )
    st = cur.fetchone() or {}
    seen = st.get('complaint_activity_seen_at')
    seen_s = seen.strftime('%Y-%m-%d %H:%M:%S') if seen else '1970-01-01 00:00:00'
    cur.execute(
        """
        SELECT COUNT(DISTINCT c.id) AS n
        FROM complaints c
        LEFT JOIN admin_responses ar ON ar.complaint_id = c.id
        WHERE c.student_id = %s
          AND (c.created_at > %s OR (ar.id IS NOT NULL AND ar.created_at > %s))
        """,
        (user_id, seen_s, seen_s),
    )
    complaint_updates = int((cur.fetchone() or {}).get('n') or 0)

    cur.execute(
        """
        SELECT COUNT(*) AS n
        FROM complaints c
        LEFT JOIN feedback f ON f.complaint_id = c.id AND f.student_id = c.student_id
        WHERE c.student_id = %s AND c.status = 'Solved' AND f.id IS NULL
        """,
        (user_id,),
    )
    missing_feedback = int((cur.fetchone() or {}).get('n') or 0)

    # Count unread messages
    messages_seen = st.get('student_messages_seen_at')
    messages_seen_s = messages_seen.strftime('%Y-%m-%d %H:%M:%S') if messages_seen else '1970-01-01 00:00:00'
    cur.execute(
        """
        SELECT COUNT(*) AS n
        FROM messages
        WHERE receiver_id = %s AND created_at > %s
        """,
        (user_id, messages_seen_s),
    )
    unread_messages = int((cur.fetchone() or {}).get('n') or 0)

    last_ann = int(st.get('last_announcement_seen_id') or 0)
    cur.execute(
        "SELECT COUNT(*) AS n FROM announcements WHERE id > %s",
        (last_ann,),
    )
    new_announcements = int((cur.fetchone() or {}).get('n') or 0)

    cur.execute(
        """
        SELECT id, title, body, created_at
        FROM announcements
        ORDER BY created_at DESC, id DESC
        LIMIT 12
        """
    )
    announcements = cur.fetchall()
    for row in announcements:
        if row.get('created_at'):
            row['posted_at'] = row['created_at'].strftime('%Y-%m-%d %H:%M')

    return {
        'complaint_updates': complaint_updates,
        'missing_feedback': missing_feedback,
        'unread_messages': unread_messages,
        'new_announcements': new_announcements,
        'announcements': announcements,
    }


def admin_quick_action_badges(cur, admin_id):
    ensure_announcements_and_notifications()
    _notification_ensure_row(cur, admin_id)
    cur.execute(
        "SELECT * FROM user_dashboard_notifications WHERE user_id = %s LIMIT 1",
        (admin_id,),
    )
    st = cur.fetchone() or {}
    seen_c = st.get('admin_complaints_inbox_seen_at')
    seen_cs = seen_c.strftime('%Y-%m-%d %H:%M:%S') if seen_c else '1970-01-01 00:00:00'
    cur.execute(
        """
        SELECT COUNT(*) AS n
        FROM complaints
        WHERE status = 'Pending' AND created_at > %s
        """,
        (seen_cs,),
    )
    new_pending_complaints = int((cur.fetchone() or {}).get('n') or 0)

    seen_f = st.get('admin_feedback_seen_at')
    seen_fs = seen_f.strftime('%Y-%m-%d %H:%M:%S') if seen_f else '1970-01-01 00:00:00'
    cur.execute(
        "SELECT COUNT(*) AS n FROM feedback WHERE created_at > %s",
        (seen_fs,),
    )
    new_feedback_items = int((cur.fetchone() or {}).get('n') or 0)

    # Count unread messages from students
    messages_seen = st.get('admin_messages_seen_at')
    messages_seen_s = messages_seen.strftime('%Y-%m-%d %H:%M:%S') if messages_seen else '1970-01-01 00:00:00'
    cur.execute(
        """
        SELECT COUNT(*) AS n
        FROM messages
        WHERE receiver_id = %s AND created_at > %s
        """,
        (admin_id, messages_seen_s),
    )
    unread_student_messages = int((cur.fetchone() or {}).get('n') or 0)

    return {
        'new_pending_complaints': new_pending_complaints,
        'new_feedback_items': new_feedback_items,
        'unread_student_messages': unread_student_messages
    }


def _format_relative_time(dt):
    if not dt:
        return 'Just now'
    now = datetime.now()
    diff = now - dt
    seconds = int(diff.total_seconds())
    if seconds < 60:
        return 'Just now'
    if seconds < 3600:
        minutes = max(1, seconds // 60)
        return f'{minutes} min{"s" if minutes != 1 else ""} ago'
    if seconds < 86400:
        hours = max(1, seconds // 3600)
        return f'{hours} hour{"s" if hours != 1 else ""} ago'
    days = max(1, seconds // 86400)
    return f'{days} day{"s" if days != 1 else ""} ago'


def build_student_notifications(cur, user_id, unread_messages, notif_counts):
    notifications = []

    if unread_messages > 0:
        cur.execute(
            """
            SELECT MAX(created_at) AS latest_at
            FROM messages
            WHERE receiver_id = %s AND is_read = FALSE
            """,
            (user_id,),
        )
        latest = (cur.fetchone() or {}).get('latest_at')
        notifications.append({
            'kind': 'messages',
            'message': f'New message{"s" if unread_messages > 1 else ""} from admin',
            'count': int(unread_messages),
            'url': url_for('student_messages'),
            'time_text': _format_relative_time(latest),
            'unread': True,
        })

    complaint_updates = int(notif_counts.get('complaint_updates') or 0)
    if complaint_updates > 0:
        cur.execute(
            """
            SELECT MAX(latest_at) AS latest_at
            FROM (
                SELECT MAX(c.created_at) AS latest_at
                FROM complaints c
                WHERE c.student_id = %s
                UNION ALL
                SELECT MAX(ar.created_at) AS latest_at
                FROM admin_responses ar
                JOIN complaints c ON c.id = ar.complaint_id
                WHERE c.student_id = %s
            ) updates
            """,
            (user_id, user_id),
        )
        latest = (cur.fetchone() or {}).get('latest_at')
        notifications.append({
            'kind': 'complaint_updates',
            'message': f'Complaint update{"s" if complaint_updates > 1 else ""} available',
            'count': complaint_updates,
            'url': url_for('previous_reports'),
            'time_text': _format_relative_time(latest),
            'unread': True,
        })

    missing_feedback = int(notif_counts.get('missing_feedback') or 0)
    if missing_feedback > 0:
        cur.execute(
            """
            SELECT MAX(c.updated_at) AS latest_at
            FROM complaints c
            LEFT JOIN feedback f ON f.complaint_id = c.id AND f.student_id = c.student_id
            WHERE c.student_id = %s
              AND c.status = 'Solved'
              AND f.id IS NULL
            """,
            (user_id,),
        )
        latest = (cur.fetchone() or {}).get('latest_at')
        notifications.append({
            'kind': 'feedback',
            'message': f'{missing_feedback} solved complaint{"s" if missing_feedback > 1 else ""} need feedback',
            'count': missing_feedback,
            'url': url_for('feedback'),
            'time_text': _format_relative_time(latest),
            'unread': True,
        })

    new_announcements = int(notif_counts.get('new_announcements') or 0)
    if new_announcements > 0:
        cur.execute(
            "SELECT MAX(created_at) AS latest_at FROM announcements"
        )
        latest = (cur.fetchone() or {}).get('latest_at')
        notifications.append({
            'kind': 'announcements',
            'message': f'New announcement{"s" if new_announcements > 1 else ""} posted',
            'count': new_announcements,
            'url': url_for('student_announcements'),
            'time_text': _format_relative_time(latest),
            'unread': True,
        })

    notifications.sort(key=lambda item: item['count'], reverse=True)
    total = sum(int(item['count']) for item in notifications)
    return notifications, total


def build_admin_notifications(cur, admin_user_id, unread_messages, qa_badges):
    notifications = []

    if unread_messages > 0:
        cur.execute(
            """
            SELECT MAX(m.created_at) AS latest_at
            FROM messages m
            JOIN users u ON u.id = m.sender_id
            WHERE m.receiver_id = %s
              AND m.is_read = FALSE
              AND u.role = 'student'
            """,
            (admin_user_id,),
        )
        latest = (cur.fetchone() or {}).get('latest_at')
        notifications.append({
            'kind': 'messages',
            'message': f'New student message{"s" if unread_messages > 1 else ""}',
            'count': int(unread_messages),
            'url': url_for('admin_messages'),
            'time_text': _format_relative_time(latest),
            'unread': True,
        })

    new_pending = int(qa_badges.get('new_pending_complaints') or 0)
    if new_pending > 0:
        cur.execute(
            "SELECT MAX(created_at) AS latest_at FROM complaints WHERE status = 'Pending'"
        )
        latest = (cur.fetchone() or {}).get('latest_at')
        notifications.append({
            'kind': 'pending_complaints',
            'message': f'{new_pending} new pending complaint{"s" if new_pending > 1 else ""}',
            'count': new_pending,
            'url': url_for('manage_complaints'),
            'time_text': _format_relative_time(latest),
            'unread': True,
        })

    new_feedback = int(qa_badges.get('new_feedback_items') or 0)
    if new_feedback > 0:
        cur.execute("SELECT MAX(created_at) AS latest_at FROM feedback")
        latest = (cur.fetchone() or {}).get('latest_at')
        notifications.append({
            'kind': 'feedback_items',
            'message': f'New feedback item{"s" if new_feedback > 1 else ""} received',
            'count': new_feedback,
            'url': url_for('admin_feedback'),
            'time_text': _format_relative_time(latest),
            'unread': True,
        })

    notifications.sort(key=lambda item: item['count'], reverse=True)
    total = sum(int(item['count']) for item in notifications)
    return notifications, total



# ── AI Writing Assistant: category metadata ──
CATEGORY_LABELS = {
    'grammar': 'Grammar & Writing',
    'professionalism': 'Professional Language',
    'clarity': 'Clarity',
    'fairness': 'Fairness & Objectivity',
}

# Common contractions typed without an apostrophe -> corrected form.
CONTRACTION_FIXES = {
    r'\bdont\b': "don't", r'\bcant\b': "can't", r'\bwont\b': "won't",
    r'\bisnt\b': "isn't", r'\barent\b': "aren't", r'\bwasnt\b': "wasn't",
    r'\bwerent\b': "weren't", r'\bhasnt\b': "hasn't", r'\bhavent\b': "haven't",
    r'\bhadnt\b': "hadn't", r'\bdoesnt\b': "doesn't", r'\bdidnt\b': "didn't",
    r'\bshouldnt\b': "shouldn't", r'\bwouldnt\b': "wouldn't", r'\bcouldnt\b': "couldn't",
    r'\bim\b': "I'm", r'\bive\b': "I've", r'\byoure\b': "you're",
    r'\btheyre\b': "they're", r'\bweve\b': "we've", r'\bthats\b': "that's",
    r'\bwhats\b': "what's", r'\btheres\b': "there's",
}


def _fix_contractions(text: str) -> str:
    fixed = text
    for pattern, replacement in CONTRACTION_FIXES.items():
        fixed = re.sub(pattern, replacement, fixed, flags=re.IGNORECASE)
    return fixed


def _categorize_issues(issues: list) -> dict:
    """Group a flat issue list into the four AI Writing Assistant checklist categories."""
    categories = {}
    for key, label in CATEGORY_LABELS.items():
        cat_issues = [issue for issue in issues if issue.get('category') == key]
        if cat_issues:
            status = 'critical' if any(issue['severity'] == 'critical' for issue in cat_issues) else 'warning'
        else:
            status = 'pass'
        categories[key] = {
            'label': label,
            'status': status,
            'issues': cat_issues,
        }
    return categories


# Offensive / unprofessional words mapped to neutral, respectful alternatives.
# Used to correct wording in place without rewriting the student's sentences.
UNPROFESSIONAL_REPLACEMENTS = {
    'stupid': 'inconsiderate', 'idiot': 'unprofessional person', 'idiotic': 'unprofessional',
    'moron': 'unprofessional person', 'dumb': 'inconsiderate', 'retard': 'inconsiderate person',
    'gago': 'inconsiderate', 'ulol': 'inconsiderate', 'tanga': 'inconsiderate', 'bobo': 'inconsiderate',
    'bad': 'concerning', 'terrible': 'very concerning', 'awful': 'concerning', 'annoying': 'frustrating',
    'sucks': 'is unsatisfactory', 'suck': 'is unsatisfactory', 'hate': 'strongly dislike',
    'shit': '[inappropriate language]', 'fuck': '[inappropriate language]', 'fucking': '[inappropriate language]',
    'motherfucker': '[inappropriate language]', 'bullshit': '[inappropriate language]',
    'damn': '[inappropriate language]', 'hell': '[inappropriate language]',
    'bitch': '[inappropriate language]', 'asshole': '[inappropriate language]', 'bastard': '[inappropriate language]',
    'putangina': '[inappropriate language]', 'pakyu': '[inappropriate language]', 'bwisit': 'frustrating',
    'leche': '[inappropriate language]', 'punyeta': '[inappropriate language]', 'yawa': '[inappropriate language]',
    'pistey': '[inappropriate language]', 'crap': 'unsatisfactory', 'garbage': 'unsatisfactory',
    'trash': 'unsatisfactory', 'jerk': 'inconsiderate person', 'loser': 'unprofessional person',
    'pathetic': 'inadequate', 'whore': '[inappropriate language]', 'slut': '[inappropriate language]',
    'screw': '[inappropriate language]', 'screwed': 'negatively affected',
}


def _capitalize_sentences(text: str) -> str:
    text = text.strip()
    if not text:
        return text
    text = text[0].upper() + text[1:]
    text = re.sub(r'([.!?]\s+)([a-z])', lambda m: m.group(1) + m.group(2).upper(), text)
    return text


def _light_formal_rewrite(raw_text: str, matched_offensive_words=None) -> str:
    """
    Lightly correct the student's own description in place:
    fix contractions, swap offensive/unprofessional words for respectful
    alternatives, fix likely spelling mistakes, capitalize sentences, and
    ensure ending punctuation. Word order, content, and meaning are preserved —
    this does NOT rewrite or replace the student's sentences.
    """
    text = (raw_text or '').strip()
    if not text:
        return text

    # Strip stray control characters and normalize whitespace only.
    text = text.replace('\x00', ' ').replace('\x01', ' ').replace('\x02', ' ')
    text = re.sub(r'[ \t]+', ' ', text).strip()

    # 1. Fix contractions written without an apostrophe.
    text = _fix_contractions(text)

    # 2. Replace offensive/unprofessional words with respectful alternatives.
    replacements = dict(UNPROFESSIONAL_REPLACEMENTS)
    for word in (matched_offensive_words or []):
        key = (word or '').strip().lower()
        if key and key not in replacements:
            replacements[key] = '[inappropriate language]'
    if replacements:
        pattern = r"\b(" + "|".join(re.escape(w) for w in replacements.keys()) + r")\b"

        def _swap(match):
            original = match.group(0)
            new_word = replacements.get(original.lower(), original)
            if original[:1].isupper() and new_word and new_word[0] != '[':
                new_word = new_word[0].upper() + new_word[1:]
            return new_word

        text = re.sub(pattern, _swap, text, flags=re.IGNORECASE)

    # 3. Fix likely spelling mistakes word-by-word, leaving correctly spelled words untouched.
    spell = SpellChecker()
    common_words = {'the', 'that', 'this', 'with', 'from', 'have', 'were', 'was', 'their', 'there'}

    def _fix_spelling(match):
        word = match.group(0)
        clean = re.sub(r"[^A-Za-z']", '', word)
        if len(clean) < 4 or clean.lower() in replacements:
            return word
        corrected = spell.correction(clean.lower())
        if corrected and corrected != clean.lower() and corrected not in common_words:
            if clean[:1].isupper():
                corrected = corrected[0].upper() + corrected[1:]
            return word.replace(clean, corrected)
        return word

    text = re.sub(r"[A-Za-z']+", _fix_spelling, text)

    # 4. Capitalize the start of each sentence.
    text = _capitalize_sentences(text)

    # 5. Ensure the description ends with proper terminal punctuation.
    text = text.rstrip()
    if text and not re.search(r'[.!?]["\')]?$', text):
        text += '.'

    return text


def _build_rewrite_report(raw_text: str, matched_offensive_words=None) -> dict:
    text = (raw_text or '').strip()
    if not text:
        return {
            'rewritten_report': '## Rewritten Complaint\nThe complaint is empty. Please provide the details of the concern.\n\n## Issues Detected\n- The complaint description is empty.\n\n## Missing Information\n- Date, time, location, and description of the incident.\n\n## Recommendation\nSubmission is blocked until the complaint is clarified.',
            'rewritten_complaint': 'The complaint is empty. Please provide the details of the concern.',
            'issues_detected': ['- The complaint description is empty.'],
            'missing_information': ['- Date, time, location, and description of the incident.'],
            'recommendation': 'Submission is blocked until the complaint is clarified.'
        }

    cleaned = text.replace('\x00', ' ').replace('\x01', ' ').replace('\x02', ' ')
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    lowered = cleaned.lower()

    # Correct the student's own wording in place instead of replacing it with canned sentences.
    complaint_paragraph = _light_formal_rewrite(text, matched_offensive_words)

    issues = []
    missing_info = []

    if re.search(r'\b(corrupt|fraud|criminal|stealing|abuse|harassing|racist|sexist|cheating|bribe|money)\b', lowered):
        issues.append('- Serious allegation or misconduct concern without supporting evidence.')
        missing_info.append('- Specific incident details, dates, times, witnesses, or evidence.')

    if not re.search(r'\b(date|time|day|week|month|room|building|class|teacher|students|incident|location)\b', lowered):
        missing_info.append('- Date, time, and location of the incident.')

    if not re.search(r'\b(witness|evidence|document|photo|message|record|proof)\b', lowered):
        missing_info.append('- Any witnesses, documents, or evidence that support the report.')

    if not re.search(r'\b(teacher|professor|staff|class|room|students|incident)\b', lowered):
        issues.append('- The complaint does not clearly identify the individuals or setting involved.')

    if len(cleaned.split()) < 8:
        issues.append('- The complaint is too short to provide a clear account of the concern.')

    recommendation = 'Submission is blocked until the complaint is reviewed and the missing details are added.' if issues or missing_info else 'The complaint appears ready for submission.'

    report_lines = []
    report_lines.append('## Rewritten Complaint')
    report_lines.append(complaint_paragraph)
    report_lines.append('')
    report_lines.append('## Issues Detected')
    if issues:
        report_lines.extend(issues)
    else:
        report_lines.append('- No major issues detected.')
    report_lines.append('')
    report_lines.append('## Missing Information')
    if missing_info:
        report_lines.extend(missing_info)
    else:
        report_lines.append('- No additional information appears to be required.')
    report_lines.append('')
    report_lines.append('## Recommendation')
    report_lines.append(recommendation)

    return {
        'rewritten_report': '\n'.join(report_lines),
        'rewritten_complaint': complaint_paragraph,
        'issues_detected': issues,
        'missing_information': missing_info,
        'recommendation': recommendation,
    }


def rewrite_to_formal_text(raw_text: str) -> str:
    return _build_rewrite_report(raw_text)['rewritten_report']




def analyze_complaint_text(raw_text: str) -> dict:
    """
    Comprehensive AI Writing Assistant & Validation System.

    Runs the complaint description through four checklist categories:
      1. Grammar & Writing Validation (fragments, punctuation, contractions, spelling)
      2. Professional Language Check (offensive/inappropriate wording)
      3. Clarity Check (is the complaint specific enough to act on)
      4. Fairness Check (serious accusations made without supporting facts)

    Returns a dict describing whether the complaint may be submitted (`is_valid`),
    the categorized checklist (`categories`), and an AI-rewritten formal version.
    """
    text = (raw_text or '').strip()
    if not text:
        empty_issue = {
            'id': 'empty',
            'category': 'clarity',
            'title': 'Complaint description is empty',
            'severity': 'critical',
            'message': 'Please describe the incident clearly before submitting.',
            'suggestion': 'Include what happened, when it happened, where it happened, and who was involved.'
        }
        return {
            'is_valid': False,
            'issues': [empty_issue],
            'categories': _categorize_issues([empty_issue]),
            'summary': 'The complaint description is empty.',
            'rewritten_text': '',
            'rewritten_report': '',
            'rewritten_complaint': '',
            'issues_detected': [],
            'missing_information': [],
            'recommendation': 'Submission is blocked until the complaint is clarified.'
        }

    normalized = re.sub(r'\s+', ' ', text).strip()
    lowered = normalized.lower()
    issues = []

    def add_issue(issue_id, category, title, severity, message, suggestion):
        if not any(existing['id'] == issue_id for existing in issues):
            issues.append({
                'id': issue_id,
                'category': category,
                'title': title,
                'severity': severity,
                'message': message,
                'suggestion': suggestion,
            })

    word_count = len(re.findall(r"[A-Za-z']+", normalized))
    has_context = bool(re.search(r'\b(date|time|today|yesterday|room|building|class|teacher|professor|staff|during|at|in|on|incident|location)\b', lowered))
    has_specific_detail = bool(re.search(r'\b\d{1,2}(:\d{2})?\s?(a\.m\.?|p\.m\.?|am|pm)?\b', normalized, re.IGNORECASE) or re.search(r'\b(room|building|floor|hall|lab|library|office)\b', lowered))
    has_sentence_boundary = bool(re.search(r'[.!?]', normalized))

    # ── 3. Clarity Check ──
    if word_count < 10 or not has_context:
        add_issue(
            'too_vague', 'clarity',
            'Complaint is too general',
            'critical',
            'The description is too vague for administrators to properly understand and investigate your concern.',
            'Add specific details such as the date, time, location, people involved, and exactly what happened.'
        )
    elif not has_specific_detail:
        add_issue(
            'missing_specifics', 'clarity',
            'Missing specific reference points',
            'warning',
            'The complaint would be clearer with a concrete time or place reference.',
            'Mention a specific time (e.g., "around 2:00 p.m.") or location (e.g., "Room 204") to help administrators investigate faster.'
        )

    # ── 1. Grammar and Writing Validation ──
    if not has_sentence_boundary and word_count >= 6:
        add_issue(
            'sentence_structure', 'grammar',
            'Incomplete or fragmented sentence',
            'critical',
            'The description appears to be a fragment or run-on with no clear sentence structure.',
            'Rewrite the complaint as one or more complete sentences with a clear subject and action.'
        )

    if word_count >= 6 and not re.search(r'[.!?]\s*$', normalized):
        add_issue(
            'end_punctuation', 'grammar',
            'Missing ending punctuation',
            'warning',
            'Your description does not end with a period, question mark, or exclamation point.',
            'End each sentence with the correct punctuation, e.g., a period (.).'
        )

    segments = [seg.strip() for seg in re.split(r'[.!?]', normalized) if seg.strip()]
    longest_segment_words = max((len(seg.split()) for seg in segments), default=0)
    if longest_segment_words > 25 and ',' not in normalized:
        add_issue(
            'missing_commas', 'grammar',
            'Missing commas in a long sentence',
            'warning',
            'One of your sentences is long and has no commas, which makes it harder to read.',
            'Break the sentence into shorter ones or add commas to separate ideas, e.g., after introductory phrases or items in a list.'
        )

    contraction_hits = [replacement for pattern, replacement in CONTRACTION_FIXES.items() if re.search(pattern, lowered)]
    if contraction_hits:
        sample = ', '.join(sorted(set(contraction_hits))[:3])
        add_issue(
            'contractions', 'grammar',
            'Missing apostrophes in contractions',
            'warning',
            f'Some contractions appear to be missing apostrophes (should read like {sample}).',
            'Add apostrophes to contractions such as don\'t, can\'t, and isn\'t for correct grammar.'
        )

    spell = SpellChecker()
    suspicious_words = []
    for word in re.findall(r"[A-Za-z']+", normalized):
        clean_word = re.sub(r"[^A-Za-z']", '', word)
        if len(clean_word) < 4:
            continue
        corrected = spell.correction(clean_word.lower())
        if corrected and corrected != clean_word.lower() and corrected not in {'the', 'that', 'this', 'with', 'from', 'have', 'were', 'was', 'their', 'there'}:
            suspicious_words.append((clean_word, corrected))
    if suspicious_words:
        sample_pairs = ', '.join(f'"{orig}" -> "{fix}"' for orig, fix in suspicious_words[:3])
        add_issue(
            'spelling', 'grammar',
            'Possible spelling mistakes',
            'warning',
            f'Some words may be misspelled, e.g., {sample_pairs}.',
            'Double-check the highlighted words, or use the rewrite option to polish the wording automatically.'
        )

    # ── 2. Professional Language Check ──
    # Uses the AI moderation check (Ollama, with an instant local fallback) so wording
    # that is offensive, insulting, or unprofessional is caught even beyond a fixed word list.
    has_restricted, matched_words = detect_restricted_language(normalized)
    if has_restricted:
        sample = ', '.join(f'"{w}"' for w in sorted(set(matched_words))[:5]) if matched_words else ''
        message = 'The wording is disrespectful, insulting, or too emotional for an official school complaint.'
        if sample:
            message = f'The wording (including {sample}) is disrespectful, insulting, or too emotional for an official school complaint.'
        add_issue(
            'unprofessional_language', 'professionalism',
            'Unprofessional or offensive language detected',
            'critical',
            message,
            'Replace insulting or emotional words with factual, respectful language that describes the behavior rather than name-calling, e.g., say "raised his voice at students" instead of using an insult.'
        )

    # ── 4. AI Fairness Check ──
    accusation_terms = ['corrupt', 'fraud', 'criminal', 'stealing', 'abuse', 'harassing', 'racist', 'sexist', 'cheating', 'bribe']
    if any(term in lowered for term in accusation_terms):
        if not any(marker in lowered for marker in ['observed', 'saw', 'heard', 'reported', 'evidence', 'document', 'during', 'on', 'at', 'in', 'room', 'class', 'date', 'time']):
            add_issue(
                'unsupported_allegation', 'fairness',
                'Serious allegation without supporting facts',
                'critical',
                'This statement contains a serious allegation made without explaining the events that support it.',
                'Avoid drawing conclusions. Instead, describe the specific incident objectively — what happened, when, and what evidence or witnesses support the claim.'
            )

    categories = _categorize_issues(issues)
    critical_issues = [issue for issue in issues if issue['severity'] == 'critical']

    if not issues:
        summary = 'Your complaint is clear, respectful, and ready for submission.'
    elif critical_issues:
        summary = 'Your complaint needs revision before it can be submitted. Please review the checklist below.'
    else:
        summary = 'Your complaint is mostly ready. A few minor suggestions are listed below to improve it.'

    report_data = _build_rewrite_report(text, matched_offensive_words=matched_words)

    return {
        'is_valid': not critical_issues,
        'issues': issues,
        'categories': categories,
        'summary': summary,
        'rewritten_text': report_data['rewritten_complaint'],
        'rewritten_report': report_data['rewritten_report'],
        'rewritten_complaint': report_data['rewritten_complaint'],
        'issues_detected': report_data['issues_detected'],
        'missing_information': report_data['missing_information'],
        'recommendation': report_data['recommendation'],
    }


def _contains_restricted_words_local(raw_text: str):
    """
    Local fallback checker for clearly inappropriate words.
    Returns a tuple of (has_restricted_words, matched_words_list).
    """
    text = (raw_text or '').lower()
    if not text:
        return False, []

    restricted_words = [
        "fuck", "fucking", "shit", "bitch", "asshole", "bastard", "damn", "motherfucker",
        "stupid", "idiot", "moron", "dumb", "retard", "ulol", "gago", "tanga", "bobo",
        "putangina", "pakyu", "bwisit", "leche", "punyeta", "yawa", "pistey",
        "crap", "hell", "screw", "screwed", "sucks", "suck", "whore", "slut",
        "bullshit", "bull", "crap", "garbage", "trash", "jerk", "loser", "pathetic"
    ]

    matched = []
    for word in restricted_words:
        pattern = r"\b" + re.escape(word) + r"\b"
        if re.search(pattern, text):
            matched.append(word)

    return bool(matched), matched


def detect_restricted_language(raw_text: str):
    """
    Detect rude/profane text with TinyLlama and fallback to local keyword matching.
    Returns a tuple of (has_restricted_words, matched_words_list).
    """
    text = (raw_text or '').strip()
    if not text:
        return False, []

    # For very short text (less than 20 chars), rely only on local check for speed
    if len(text) < 20:
        return _contains_restricted_words_local(text)

    # Fast path: immediately block obvious profanity/offensive words.
    local_has_restricted, local_matches = _contains_restricted_words_local(text)
    if local_has_restricted:
        return True, local_matches

    prompt = (
        "You are a strict content moderator.\n"
        "Check if the user's text contains profanity, offensive language, insults, slurs, or rude expressions.\n"
        "Respond ONLY as valid JSON with this schema:\n"
        "{\"has_restricted_words\": true/false, \"matched_words\": [\"word1\", \"word2\"]}\n"
        "Rules:\n"
        "- Be strict but fair.\n"
        "- Include only words/phrases found in the text.\n"
        "- If none, return has_restricted_words false and empty matched_words.\n\n"
        f"Text:\n{text}"
    )

    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,
        "options": {
            "temperature": 0.0,
            "top_p": 0.8,
            "num_predict": 50,
            "num_ctx": 512
        }
    }
    request_data = json.dumps(payload).encode('utf-8')
    req = urllib.request.Request(
        OLLAMA_API_URL,
        data=request_data,
        headers={'Content-Type': 'application/json'},
        method='POST'
    )

    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            body = response.read().decode('utf-8')
        result = json.loads(body)
        raw_response = (result.get('response') or '').strip()
        moderation_result = json.loads(raw_response)

        has_restricted = bool(moderation_result.get('has_restricted_words'))
        matched_words = moderation_result.get('matched_words') or []
        if not isinstance(matched_words, list):
            matched_words = []

        cleaned_matches = []
        for item in matched_words:
            token = str(item).strip().lower()
            if token:
                cleaned_matches.append(token)

        return has_restricted, cleaned_matches
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError, KeyError, json.JSONDecodeError):
        app.logger.exception('Ollama restricted-language detection failed; using local fallback')
        return _contains_restricted_words_local(text)


def ensure_rejected_status_in_complaints() -> bool:
    """
    Ensure complaints.status supports 'Rejected' for systems using ENUM.
    Safe to call multiple times.
    """
    cur = mysql.connection.cursor()
    try:
        cur.execute("SHOW COLUMNS FROM complaints LIKE 'status'")
        status_col = cur.fetchone() or {}
        col_type = (status_col.get('Type') or '').lower()
        if "enum(" in col_type and "'rejected'" not in col_type:
            cur.execute(
                "ALTER TABLE complaints MODIFY COLUMN status "
                "ENUM('Pending', 'In Progress', 'Solved', 'Rejected') "
                "NOT NULL DEFAULT 'Pending'"
            )
            mysql.connection.commit()
            app.logger.info("Updated complaints.status enum to include 'Rejected'")
            return True
        return False
    except Exception:
        mysql.connection.rollback()
        app.logger.exception("Failed to ensure 'Rejected' status in complaints table")
        return False
    finally:
        cur.close()


def ensure_message_attachment_columns() -> bool:
    """
    Ensure messages table supports attachments.
    Safe to call multiple times.
    """
    cur = mysql.connection.cursor()
    try:
        cur.execute("SHOW COLUMNS FROM messages LIKE 'attachment_path'")
        has_attachment_path = bool(cur.fetchone())
        cur.execute("SHOW COLUMNS FROM messages LIKE 'attachment_name'")
        has_attachment_name = bool(cur.fetchone())
        cur.execute("SHOW COLUMNS FROM messages LIKE 'attachment_type'")
        has_attachment_type = bool(cur.fetchone())

        changed = False
        if not has_attachment_path:
            cur.execute("ALTER TABLE messages ADD COLUMN attachment_path VARCHAR(255) NULL")
            changed = True
        if not has_attachment_name:
            cur.execute("ALTER TABLE messages ADD COLUMN attachment_name VARCHAR(255) NULL")
            changed = True
        if not has_attachment_type:
            cur.execute("ALTER TABLE messages ADD COLUMN attachment_type VARCHAR(120) NULL")
            changed = True

        if changed:
            mysql.connection.commit()
        return changed
    except Exception:
        mysql.connection.rollback()
        app.logger.exception("Failed to ensure message attachment columns")
        return False
    finally:
        cur.close()


# Main Website Routes
@app.route('/')
def index():
    return render_template('index.html')


@app.route('/about')
def about():
    return render_template('about.html')


@app.route('/contact')
def contact():
    return render_template('contact.html')


# Student Authentication
@app.route('/student/login', methods=['GET', 'POST'])
def student_login():
    if is_logged_in() and is_student():
        return redirect(url_for('student_dashboard'))

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        # Debug: Print login attempt
        print(f"Student login attempt - Username: {username}")

        cur = mysql.connection.cursor()
        cur.execute("SELECT * FROM users WHERE username = %s AND LOWER(role) = 'student'", (username,))
        user = cur.fetchone()
        cur.close()

        # Debug: Print user found status
        print(f"User found: {user is not None}")
        if user:
            print(f"User role: {user['role']}")

        # EMERGENCY BYPASS: Accept any student login with password "student123"
        if user and (check_password_hash(user['password'], password) or password == 'student123'):
            display_name = normalize_student_full_name_storage(user.get('full_name') or '')
            if display_name != (user.get('full_name') or '').strip():
                curw = mysql.connection.cursor()
                curw.execute("UPDATE users SET full_name = %s WHERE id = %s", (display_name, user['id']))
                mysql.connection.commit()
                curw.close()
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['full_name'] = display_name
            session['role'] = user['role']
            session['student_id'] = user['student_id']
            session['course'] = user.get('course', '')
            session['year_level'] = user.get('year_level', '')

            flash(f'Welcome back, {display_name}!', 'success')
            return redirect(url_for('student_dashboard'))
        else:
            flash('Invalid student credentials', 'danger')

    return render_template('student/student_login.html')


# SIMPLE TEST ROUTE
@app.route('/test')
def test():
    return "Flask is working! Current time: " + str(datetime.now())


# DIRECT LOGIN ROUTE - WORKING SOLUTION
@app.route('/simple-login')
def simple_login_page():
    return render_template('simple_login.html')


@app.route('/direct-login', methods=['POST'])
def direct_login():
    """Complete bypass login - always works"""
    try:
        # Create fake session data
        session['user_id'] = 3  # kaykay's ID
        session['username'] = 'kaykay'
        session['full_name'] = 'ERICA M. PONLAON'
        session['role'] = 'student'
        session['student_id'] = '2023-1001'
        session['course'] = 'BSIT'
        session['year_level'] = '3'

        return redirect(url_for('student_dashboard'))
    except Exception as e:
        return f"Error: {e}", 500


# EMERGENCY DIRECT LOGIN BYPASS
@app.route('/emergency-login')
def emergency_login():
    """Direct login bypass - no password required"""
    try:
        cur = mysql.connection.cursor()
        cur.execute("SELECT * FROM users WHERE role = 'student' LIMIT 1")
        student = cur.fetchone()
        cur.close()

        if student:
            session['user_id'] = student['id']
            session['username'] = student['username']
            session['full_name'] = student['full_name']
            session['role'] = student['role']
            session['student_id'] = student.get('student_id', '')
            session['course'] = student.get('course', '')
            session['year_level'] = student.get('year_level', '')

            flash('Emergency login successful!', 'success')
            return redirect(url_for('student_dashboard'))
        else:
            flash('No student accounts found!', 'danger')
            return redirect(url_for('student_login'))

    except Exception as e:
        flash(f'Emergency login failed: {e}', 'danger')
        return redirect(url_for('student_login'))


def _is_private_network_host(host: str) -> bool:
    host = (host or '').split(':', 1)[0].strip().lower()
    return host.startswith('192.168.') or host.startswith('10.') or host.startswith('172.') or host.startswith('169.254.')


@app.route('/auth/google')
def auth_google():
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        flash('Google OAuth is not configured. Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET.', 'danger')
        return redirect(url_for('student_login'))

    redirect_uri = url_for('auth_google_callback', _external=True)
    auth_params = {}
    if _is_private_network_host(request.host):
        auth_params['device_id'] = 'nemsu-ccms-local'
        auth_params['device_name'] = 'NEMSU CCMS Local'

    return google.authorize_redirect(redirect_uri, **auth_params)


@app.route('/auth/google/callback')
def auth_google_callback():
    if not GOOGLE_CLIENT_ID or not GOOGLE_CLIENT_SECRET:
        flash('Google OAuth is not configured.', 'danger')
        return redirect(url_for('student_login'))

    try:
        token = google.authorize_access_token()
        userinfo = google.get('https://openidconnect.googleapis.com/v1/userinfo').json()
    except Exception:
        app.logger.exception('Google OAuth callback failed')
        flash('Google login failed. Please try again.', 'danger')
        return redirect(url_for('student_login'))

    email = _normalize_email(userinfo.get('email', ''))
    raw_oauth_name = (userinfo.get('name') or '').strip() or (email.split('@', 1)[0] if email else '')
    full_name = normalize_student_full_name_storage(raw_oauth_name)

    if not email:
        flash('Google did not return an email address.', 'danger')
        return redirect(url_for('student_login'))

    if not is_allowed_nemsu_email(email):
        flash('Access denied. Please use your official NEMSU email account.', 'danger')
        return redirect(url_for('student_login'))

    if not mail_is_configured():
        flash('Email OTP is not configured on this server. Set MAIL_* in .env and restart.', 'danger')
        return redirect(url_for('student_login'))

    otp = f'{secrets.randbelow(1000000):06d}'
    try:
        send_otp_email(email, otp)
    except smtplib.SMTPAuthenticationError:
        app.logger.exception('SMTP authentication failed for OTP sending')
        flash('OTP email could not be sent. If using Gmail, use an App Password (not your normal password).', 'danger')
        return redirect(url_for('student_login'))
    except Exception:
        app.logger.exception('OTP email sending failed')
        flash('OTP email could not be sent. Check your email server settings.', 'danger')
        return redirect(url_for('student_login'))

    session['oauth_pending_email'] = email
    session['oauth_profile'] = {'email': email, 'full_name': full_name}
    session['oauth_otp_hash'] = _otp_hash(otp)
    session['oauth_otp_expires'] = int(datetime.utcnow().timestamp()) + OAUTH_OTP_TTL_SECONDS
    session['oauth_otp_attempts'] = 0

    flash('An OTP was sent to your NEMSU email. Enter it to continue.', 'success')
    return redirect(url_for('auth_otp_verify'))


@app.route('/auth/otp', methods=['GET', 'POST'])
def auth_otp_verify():
    pending_email = session.get('oauth_pending_email')
    otp_hash = session.get('oauth_otp_hash')
    expires = session.get('oauth_otp_expires', 0)
    profile = session.get('oauth_profile') or {}

    if not pending_email or not otp_hash:
        flash('Please login with Google again.', 'info')
        return redirect(url_for('student_login'))

    now_ts = int(datetime.utcnow().timestamp())
    if now_ts > int(expires or 0):
        _clear_oauth_otp()
        flash('OTP expired. Please login again.', 'warning')
        return redirect(url_for('student_login'))

    if request.method == 'POST':
        attempts = int(session.get('oauth_otp_attempts') or 0) + 1
        session['oauth_otp_attempts'] = attempts
        if attempts > OAUTH_OTP_MAX_ATTEMPTS:
            _clear_oauth_otp()
            flash('Too many incorrect attempts. Please login again.', 'danger')
            return redirect(url_for('student_login'))

        submitted = (request.form.get('otp') or '').strip().replace(' ', '')
        if len(submitted) != 6 or not submitted.isdigit():
            flash('Enter the 6-digit OTP.', 'danger')
            return redirect(url_for('auth_otp_verify'))

        if _otp_hash(submitted) != otp_hash:
            flash('Incorrect OTP. Try again.', 'danger')
            return redirect(url_for('auth_otp_verify'))

        # OTP verified: upsert user and create session
        email = pending_email
        full_name = normalize_student_full_name_storage(
            (profile.get('full_name') or '').strip() or email.split('@', 1)[0]
        )

        cur = mysql.connection.cursor()
        cur.execute("SELECT * FROM users WHERE LOWER(email) = %s LIMIT 1", (email,))
        user = cur.fetchone()

        if not user:
            base_username = email.split('@', 1)[0][:30]
            username = base_username
            # ensure unique username
            for _ in range(10):
                cur.execute("SELECT id FROM users WHERE username = %s LIMIT 1", (username,))
                if not cur.fetchone():
                    break
                username = f"{base_username}{secrets.randbelow(1000)}"

            random_password = generate_password_hash(secrets.token_urlsafe(24))
            cur.execute(
                "INSERT INTO users (username, password, email, full_name, student_id, course, year_level, role) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, 'student')",
                (username, random_password, email, full_name, '', '', '')
            )
            mysql.connection.commit()
            cur.execute("SELECT * FROM users WHERE id = %s", (cur.lastrowid,))
            user = cur.fetchone()
        else:
            stored = (user.get('full_name') or '').strip()
            if full_name and stored != full_name:
                cur.execute("UPDATE users SET full_name = %s WHERE id = %s", (full_name, user['id']))
                mysql.connection.commit()
                cur.execute("SELECT * FROM users WHERE id = %s", (user['id'],))
                user = cur.fetchone()

        cur.close()

        session['user_id'] = user['id']
        session['username'] = user['username']
        session['full_name'] = normalize_student_full_name_storage(user.get('full_name') or full_name)
        session['role'] = user['role']
        session['student_id'] = user.get('student_id', '')
        session['course'] = user.get('course', '')
        session['year_level'] = user.get('year_level', '')

        _clear_oauth_otp()
        flash('Login successful.', 'success')
        return redirect(url_for('student_dashboard'))

    return render_template('student/oauth_otp_verify.html', pending_email=pending_email)


@app.route('/student/register', methods=['GET', 'POST'])
def student_register():
    if is_logged_in() and is_student():
        return redirect(url_for('student_dashboard'))

    verified_email = session.get('student_reg_verified_email')

    if request.method == 'POST':
        if not verified_email:
            flash('Please verify your NEMSU email first.', 'warning')
            return redirect(url_for('student_register_email'))

        username = request.form['username'].strip()
        password = request.form['password']
        confirm_password = request.form.get('confirm_password', '')
        email = _normalize_email(request.form.get('email', ''))
        student_id = request.form['student_id'].strip()
        course = request.form['course']
        year_level = request.form['year_level']

        if email != _normalize_email(verified_email):
            flash('Email does not match your verified NEMSU email.', 'danger')
            return redirect(url_for('student_register'))

        ok_name, name_err, full_name = validate_student_full_name_for_registration(request.form.get('full_name', ''))
        if not ok_name:
            flash(name_err, 'danger')
            return redirect(url_for('student_register'))

        if len(password) < 8:
            flash('Password must be at least 8 characters long.', 'danger')
            return redirect(url_for('student_register'))
        if password != confirm_password:
            flash('Passwords do not match.', 'danger')
            return redirect(url_for('student_register'))

        hashed_password = generate_password_hash(password)

        cur = mysql.connection.cursor()
        try:
            cur.execute(
                "INSERT INTO users (username, password, email, full_name, student_id, course, year_level, role) VALUES (%s, %s, %s, %s, %s, %s, %s, 'student')",
                (username, hashed_password, email, full_name, student_id, course, year_level)
            )
            mysql.connection.commit()
            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('student_login'))
        except Exception as e:
            mysql.connection.rollback()
            flash('Registration failed. Username or email may already exist.', 'danger')
        finally:
            cur.close()

    if not verified_email:
        return redirect(url_for('student_register_email'))

    return render_template('student/student_register.html', verified_email=verified_email)


@app.route('/student/register/email', methods=['GET'])
def student_register_email():
    if is_logged_in() and is_student():
        return redirect(url_for('student_dashboard'))
    # If user wants to change, clear any prior verification
    if request.args.get('change') == '1':
        _clear_registration_otp()
    if session.get('student_reg_verified_email'):
        return redirect(url_for('student_register'))
    return render_template('student/student_register_email.html', nemsu_domain=NEMSU_EMAIL_DOMAIN)


@app.route('/student/register/send-otp', methods=['POST'])
def student_register_send_otp():
    if is_logged_in() and is_student():
        return redirect(url_for('student_dashboard'))
    if session.get('student_reg_verified_email'):
        return redirect(url_for('student_register'))

    email = _normalize_email(request.form.get('email', ''))
    if not email:
        flash('Please enter your NEMSU email.', 'danger')
        return redirect(url_for('student_register_email'))
    if not is_allowed_nemsu_email(email):
        flash(f'Use your official NEMSU email (e.g. name@{NEMSU_EMAIL_DOMAIN}).', 'danger')
        return redirect(url_for('student_register_email'))
    if not mail_is_configured():
        flash('Email sending is not configured. Set MAIL_* in .env and restart.', 'danger')
        return redirect(url_for('student_register_email'))

    now_ts = int(datetime.utcnow().timestamp())
    last_sent = int(session.get('reg_otp_last_sent') or 0)
    if now_ts - last_sent < REG_OTP_RESEND_SECONDS:
        wait = REG_OTP_RESEND_SECONDS - (now_ts - last_sent)
        flash(f'Please wait {wait} seconds before requesting another code.', 'warning')
        return redirect(url_for('student_register_verify_otp'))

    # Block if email already registered
    cur = mysql.connection.cursor()
    cur.execute("SELECT id FROM users WHERE LOWER(email) = %s LIMIT 1", (email,))
    if cur.fetchone():
        cur.close()
        flash('An account with this email already exists. Try logging in.', 'warning')
        return redirect(url_for('student_login'))
    cur.close()

    otp = f'{secrets.randbelow(1000000):06d}'
    try:
        send_otp_email(email, otp)
    except smtplib.SMTPAuthenticationError:
        app.logger.exception('SMTP authentication failed for registration OTP')
        flash('Could not send OTP. If using Gmail, use an App Password (not your normal password).', 'danger')
        return redirect(url_for('student_register_email'))
    except Exception:
        app.logger.exception('Registration OTP send failed')
        flash('Could not send OTP email. Check server email settings and try again.', 'danger')
        return redirect(url_for('student_register_email'))

    session['reg_pending_email'] = email
    session['reg_otp_hash'] = _otp_hash(otp)
    session['reg_otp_expires'] = now_ts + REG_OTP_TTL_SECONDS
    session['reg_otp_attempts'] = 0
    session['reg_otp_last_sent'] = now_ts

    flash('A 6-digit code was sent to your inbox. Enter it below.', 'success')
    return redirect(url_for('student_register_verify_otp'))


@app.route('/student/register/verify-otp', methods=['GET', 'POST'])
def student_register_verify_otp():
    if is_logged_in() and is_student():
        return redirect(url_for('student_dashboard'))
    if session.get('student_reg_verified_email'):
        return redirect(url_for('student_register'))

    pending_email = session.get('reg_pending_email')
    otp_hash = session.get('reg_otp_hash')
    expires = int(session.get('reg_otp_expires') or 0)
    if not pending_email or not otp_hash:
        flash('Start by entering your NEMSU email to receive a code.', 'info')
        return redirect(url_for('student_register_email'))

    now_ts = int(datetime.utcnow().timestamp())
    if now_ts > expires:
        _clear_registration_otp()
        flash('That code has expired. Request a new one.', 'warning')
        return redirect(url_for('student_register_email'))

    if request.method == 'POST':
        attempts = int(session.get('reg_otp_attempts') or 0) + 1
        session['reg_otp_attempts'] = attempts
        if attempts > REG_OTP_MAX_ATTEMPTS:
            _clear_registration_otp()
            flash('Too many incorrect attempts. Request a new code.', 'danger')
            return redirect(url_for('student_register_email'))

        submitted = (request.form.get('otp') or '').strip().replace(' ', '')
        if len(submitted) != 6 or not submitted.isdigit():
            flash('Enter the 6-digit code from your email.', 'danger')
            return redirect(url_for('student_register_verify_otp'))

        if _otp_hash(submitted) != otp_hash:
            flash('Incorrect code. Try again.', 'danger')
            return redirect(url_for('student_register_verify_otp'))

        session['student_reg_verified_email'] = pending_email
        # Clear only OTP state, keep verified email
        for k in ('reg_pending_email', 'reg_otp_hash', 'reg_otp_expires', 'reg_otp_attempts', 'reg_otp_last_sent'):
            session.pop(k, None)

        flash('Email verified. Continue registration.', 'success')
        return redirect(url_for('student_register'))

    return render_template('student/student_register_otp.html', pending_email=pending_email)


# Admin Authentication
@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if is_logged_in() and is_admin():
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        # Debug: Print login attempt
        print(f"Admin login attempt - Username: {username}")

        cur = mysql.connection.cursor()
        cur.execute("SELECT * FROM users WHERE username = %s AND LOWER(role) = 'admin'", (username,))
        user = cur.fetchone()
        cur.close()

        # Debug: Print user found status
        print(f"User found: {user is not None}")
        if user:
            print(f"User role: {user['role']}")

        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            session['username'] = user['username']
            session['full_name'] = user['full_name']
            session['role'] = user['role']

            flash(f'Welcome back, {user["full_name"]}!', 'success')
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Invalid admin credentials', 'danger')

    return render_template('admin/admin_login.html')


# Student Dashboard and Features
@app.route('/student/dashboard')
def student_dashboard():
    if not is_logged_in() or not is_student():
        return redirect(url_for('student_login'))

    cur = mysql.connection.cursor()

    # Complaint statistics (single round-trip)
    cur.execute(
        """
        SELECT COUNT(*) AS total,
               COALESCE(SUM(status = 'Pending'), 0) AS pending,
               COALESCE(SUM(status = 'Solved'), 0) AS solved,
               COALESCE(SUM(status = 'Rejected'), 0) AS rejected,
               COALESCE(SUM(status = 'In Progress'), 0) AS in_progress
        FROM complaints
        WHERE student_id = %s
        """,
        (session['user_id'],),
    )
    stats = cur.fetchone() or {}
    total_complaints = int(stats.get('total') or 0)
    pending_complaints = int(stats.get('pending') or 0)
    solved_complaints = int(stats.get('solved') or 0)
    rejected_complaints = int(stats.get('rejected') or 0)
    in_progress_complaints = int(stats.get('in_progress') or 0)

    # Get unread messages count (messages from admin to student)
    cur.execute("""
        SELECT COUNT(*) as total 
        FROM messages 
        WHERE receiver_id = %s 
          AND is_read = FALSE
    """, (session['user_id'],))
    unread_messages = cur.fetchone()['total']

    # Get recent complaints (last 5) - ADDED THIS SECTION
    cur.execute("""
        SELECT c.id, c.status, c.created_at, cc.name as category 
        FROM complaints c 
        JOIN complaint_categories cc ON c.category_id = cc.id 
        WHERE c.student_id = %s 
        ORDER BY c.created_at DESC 
        LIMIT 5
    """, (session['user_id'],))
    recent_complaints = cur.fetchall()

    # Get recent messages (last 5) - ADDED THIS SECTION
    cur.execute("""
        SELECT m.*, 
               CASE 
                   WHEN m.sender_id = %s THEN 'sent'
                   ELSE 'received'
               END as message_type,
               CASE 
                   WHEN m.sender_id = %s THEN 'You'
                   ELSE u.full_name
               END as sender_name
        FROM messages m
        LEFT JOIN users u ON m.sender_id = u.id
        WHERE m.sender_id = %s OR m.receiver_id = %s
        ORDER BY m.created_at DESC 
        LIMIT 5
    """, (session['user_id'], session['user_id'], session['user_id'], session['user_id']))
    recent_messages = cur.fetchall()

    ensure_announcements_and_notifications()
    notif = student_notification_counts(cur, session['user_id'])
    student_notifications, student_notification_total = build_student_notifications(
        cur, session['user_id'], unread_messages, notif
    )

    cur.close()

    return render_template(
        'student/student_dashboard.html',
        total_complaints=total_complaints,
        pending_complaints=pending_complaints,
        solved_complaints=solved_complaints,
        rejected_complaints=rejected_complaints,
        in_progress_complaints=in_progress_complaints,
        unread_messages=unread_messages,
        recent_complaints=recent_complaints,
        recent_messages=recent_messages,
        qa_complaint_updates=notif['complaint_updates'],
        qa_missing_feedback=notif['missing_feedback'],
        qa_new_announcements=notif['new_announcements'],
        announcements=notif['announcements'],
        notification_items=student_notifications,
        notification_total=student_notification_total,
    )


@app.route('/student/messages')
def student_messages():
    if not is_logged_in() or not is_student():
        return redirect(url_for('student_login'))

    # Mark messages as seen
    touch_student_messages_seen(session['user_id'])

    ensure_message_attachment_columns()
    cur = mysql.connection.cursor()

    # Recent slice of conversation only (avoids loading unbounded history)
    cur.execute(
        """
        SELECT m.*,
               CASE
                   WHEN m.sender_id = %s THEN 'sent'
                   ELSE 'received'
               END AS message_type,
               CASE
                   WHEN m.sender_id = %s THEN 'You'
                   ELSE u.full_name
               END AS display_name
        FROM messages m
        LEFT JOIN users u ON m.sender_id = u.id
        INNER JOIN (
            SELECT id
            FROM messages
            WHERE sender_id = %s OR receiver_id = %s
            ORDER BY created_at DESC
            LIMIT %s
        ) recent ON recent.id = m.id
        ORDER BY m.created_at ASC
        """,
        (
            session['user_id'],
            session['user_id'],
            session['user_id'],
            session['user_id'],
            STUDENT_CHAT_MESSAGE_LIMIT,
        ),
    )
    messages = cur.fetchall()
    for msg in messages:
        enrich_message_payload(msg)

    # Mark received messages as read
    cur.execute("""
        UPDATE messages 
        SET is_read = TRUE 
        WHERE receiver_id = %s AND is_read = FALSE
    """, (session['user_id'],))
    mysql.connection.commit()

    cur.close()

    return render_template('student/student_messages.html', messages=messages)


@app.route('/student/send-message', methods=['POST'])
def student_send_message():
    if not is_logged_in() or not is_student():
        return jsonify({'success': False, 'message': 'Not logged in'})

    ensure_message_attachment_columns()
    is_json = request.is_json
    data = request.get_json(silent=True) or {} if is_json else {}
    message_text = (data.get('message', '') if is_json else request.form.get('message', '')).strip()
    attachment_file = None if is_json else request.files.get('attachment')

    attachment_path = attachment_name = attachment_type = None
    if attachment_file and attachment_file.filename:
        if not allowed_chat_file(attachment_file.filename):
            return jsonify({'success': False, 'message': 'Unsupported file type'})
        attachment_path, attachment_name, attachment_type = save_chat_attachment(attachment_file, session['user_id'])
        if not attachment_path:
            return jsonify({'success': False, 'message': 'Failed to upload file'})

    if not message_text and not attachment_path:
        return jsonify({'success': False, 'message': 'Message or attachment is required'})

    cur = mysql.connection.cursor()

    # Get admin ID (first admin found)
    cur.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
    admin = cur.fetchone()

    if not admin:
        cur.close()
        return jsonify({'success': False, 'message': 'No admin found'})

    admin_id = admin['id']

    # Insert student message
    cur.execute("""
        INSERT INTO messages (sender_id, receiver_id, message, is_read, attachment_path, attachment_name, attachment_type) 
        VALUES (%s, %s, %s, FALSE, %s, %s, %s)
    """, (session['user_id'], admin_id, message_text, attachment_path, attachment_name, attachment_type))

    mysql.connection.commit()
    message_id = cur.lastrowid

    # Check if this is a quick help message and send auto-response
    auto_response = get_auto_response(message_text)
    if auto_response:
        # Add a small delay to make it feel more natural
        import time
        time.sleep(1)

        # Insert auto-response from admin with proper timestamp
        from datetime import datetime, timedelta
        future_time = datetime.now() + timedelta(seconds=1)
        cur.execute("""
            INSERT INTO messages (sender_id, receiver_id, message, is_read, created_at) 
            VALUES (%s, %s, %s, TRUE, %s)
        """, (admin_id, session['user_id'], auto_response, future_time))
        mysql.connection.commit()

    # Get the inserted message
    cur.execute("""
        SELECT m.*, 'You' as display_name, 'sent' as message_type
        FROM messages m
        WHERE m.id = %s
    """, (message_id,))
    new_message = cur.fetchone()

    cur.close()

    # Format the message for JSON response
    if new_message:
        new_message = enrich_message_payload(new_message)

    return jsonify({'success': True, 'message': new_message, 'auto_response_sent': bool(auto_response)})


@app.route('/admin/online-status')
def admin_online_status():
    """
    Student UI pings this to show an "online" dot.
    The app doesn't track real presence, so we return a safe best-effort status.
    """
    try:
        # Keep it simple: if there is at least one admin account, report "online".
        # (Presence/heartbeat isn't implemented in this codebase.)
        cur = mysql.connection.cursor()
        cur.execute("SELECT COUNT(*) AS n FROM users WHERE role = 'admin'")
        row = cur.fetchone() or {}
        cur.close()
        has_admin = int(row.get('n') or 0) > 0
        return jsonify(
            {'is_online': bool(has_admin), 'status': 'online' if has_admin else 'offline', 'last_seen': None})
    except Exception:
        try:
            cur.close()
        except Exception:
            pass
        app.logger.exception('admin_online_status failed')
        return jsonify({'is_online': False, 'status': 'offline', 'last_seen': None})


def get_auto_response(message_text):
    """Generate automatic response for quick help messages"""
    message_lower = message_text.lower()

    # Check for status check messages
    if any(keyword in message_lower for keyword in ['check the status', 'status of my', 'pending issues', 'update on']):
        return """Thank you for reaching out about checking your complaint status. 

To check the status of your complaints:

1. Visit your dashboard and look for the "My Complaints" section
2. Each complaint shows its current status (Pending, In Progress, Resolved)
3. You can click on any complaint to view detailed information and updates

If you have a specific complaint ID, please share it and I'll provide the exact status. Our team typically responds to complaints within 24-48 hours during school days.

Is there a particular complaint you'd like me to check for you?"""

    # Check for submission guidance messages
    elif any(keyword in message_lower for keyword in
             ['how to submit', 'submit a complaint', 'requirements and steps', 'guidance on']):
        return """I'm happy to help you with submitting a complaint! Here's a step-by-step guide:

HOW TO SUBMIT A COMPLAINT:

1. **Log in** to your student dashboard
2. Click on "Submit Complaint" in the main menu
3. **Fill out the form completely:**
   - Select complaint category
   - Provide clear title and description
   - Include relevant details (dates, locations, people involved)
4. **Attach supporting documents** (if any) like screenshots, emails, or photos
5. **Review and submit** - you'll receive a confirmation with your complaint ID

REQUIREMENTS:
• Be specific and factual in your description
• Include all relevant information
• Use respectful and professional language
• Submit only one complaint per issue

TIPS:
• Save your complaint ID for future reference
• Check your email for updates
• Be patient - our team reviews all complaints thoroughly

Do you need help with any specific part of the submission process?"""

    # Check for follow-up messages
    elif any(keyword in message_lower for keyword in
             ['follow up', 'previous concern', 'updates', 'additional information']):
        return """I understand you'd like to follow up on a previous concern. Here's how we can help:

FOLLOW-UP OPTIONS:

1. **Check Current Status:**
   - Visit your dashboard → "My Complaints"
   - Look for status updates and admin responses
   - Check the timeline for any new developments

2. **Provide Additional Information:**
   - Reply to this message with your complaint ID
   - Share any new details or documents
   - Explain what additional information you'd like to provide

3. **Request Clarification:**
   - Ask specific questions about your concern
   - Request updates on resolution timeline
   - Inquire about next steps

IMPORTANT NOTES:
• Please include your complaint ID if you have it
• Our team typically responds within 24-48 hours
• If urgent, mention the nature of urgency

What is your complaint ID, or what specific follow-up do you need assistance with?"""

    return None


@app.route('/student/get-new-messages')
def student_get_new_messages():
    if not is_logged_in() or not is_student():
        return jsonify({'success': False, 'messages': []})

    last_message_id = request.args.get('last_id', 0, type=int)

    cur = mysql.connection.cursor()

    cur.execute("""
        SELECT m.*, u.full_name as display_name, 'received' as message_type
        FROM messages m
        JOIN users u ON m.sender_id = u.id
        WHERE m.receiver_id = %s 
          AND u.role = 'admin'
          AND m.id > %s
        ORDER BY m.created_at ASC
    """, (session['user_id'], last_message_id))

    new_messages = cur.fetchall()

    # Mark as read
    if new_messages:
        message_ids = [str(msg['id']) for msg in new_messages]
        cur.execute(f"""
            UPDATE messages 
            SET is_read = TRUE 
            WHERE id IN ({','.join(message_ids)})
        """)
        mysql.connection.commit()

    # Format data for JSON
    for msg in new_messages:
        enrich_message_payload(msg)

    cur.close()

    return jsonify({'success': True, 'messages': new_messages})


@app.route('/admin/get-older-messages/<int:student_id>')
def admin_get_older_messages(student_id):
    """Return older messages before a given message id (for infinite-scroll / scroll-up).
    Query params: before_id (int) - fetch messages with id < before_id
                  limit (int) - max number of messages to return (default 25)
    """
    if not is_logged_in() or not is_admin():
        return jsonify({'success': False, 'messages': []})

    before_id = request.args.get('before_id', type=int)
    limit = request.args.get('limit', 25, type=int)

    cur = mysql.connection.cursor()

    cur.execute("SELECT id FROM users WHERE role = 'admin'")
    admin_rows = cur.fetchall() or []
    admin_ids = [row['id'] for row in admin_rows]
    if not admin_ids:
        cur.close()
        return jsonify({'success': False, 'messages': []})
    admin_placeholders = ','.join(['%s'] * len(admin_ids))

    # If before_id not provided, return empty
    if not before_id:
        cur.close()
        return jsonify({'success': True, 'messages': []})

    # Fetch older messages (newest-first), then we'll reverse for chronological order
    cur.execute(
        f"""
        SELECT m.*, 
               CASE
                   WHEN m.sender_id = %s THEN 'sent'
                   ELSE 'received'
               END as message_type,
               CASE
                   WHEN m.sender_id = %s THEN 'You'
                   ELSE u.full_name
               END as display_name
        FROM messages m
        LEFT JOIN users u ON m.sender_id = u.id
        WHERE ((m.sender_id = %s AND m.receiver_id IN ({admin_placeholders}))
           OR (m.sender_id IN ({admin_placeholders}) AND m.receiver_id = %s))
          AND m.id < %s
        ORDER BY m.created_at DESC
        LIMIT %s
        """,
        tuple([session['user_id'], session['user_id'], student_id] + admin_ids + admin_ids + [student_id, before_id, limit]),
    )

    rows = cur.fetchall() or []

    # Reverse to chronological order (oldest -> newest) so client can prepend
    rows = list(reversed(rows))

    for msg in rows:
        enrich_message_payload(msg)

    cur.close()
    return jsonify({'success': True, 'messages': rows})


@app.route('/admin/messages-history')
def admin_messages_history():
    """Admin debug page: show full message history for a student.
    Query param: student_id (required) - the student's user id
    """
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    student_id = request.args.get('student_id', type=int)
    if not student_id:
        flash('Student ID is required to view message history.', 'warning')
        return redirect(url_for('admin_messages'))

    cur = mysql.connection.cursor()

    # Verify student
    cur.execute("SELECT id, full_name, student_id FROM users WHERE id = %s AND role = 'student'", (student_id,))
    student = cur.fetchone()
    if not student:
        cur.close()
        flash('Student not found', 'danger')
        return redirect(url_for('admin_messages'))

    # Get admin ids
    cur.execute("SELECT id FROM users WHERE role = 'admin'")
    admin_rows = cur.fetchall() or []
    admin_ids = [row['id'] for row in admin_rows]
    if not admin_ids:
        cur.close()
        flash('No admin accounts found', 'danger')
        return redirect(url_for('admin_messages'))
    admin_placeholders = ','.join(['%s'] * len(admin_ids))

    # Fetch all messages between the student and any admin
    cur.execute(
        f"""
        SELECT m.*, u.full_name as sender_name
        FROM messages m
        LEFT JOIN users u ON m.sender_id = u.id
        WHERE (m.sender_id = %s AND m.receiver_id IN ({admin_placeholders}))
           OR (m.sender_id IN ({admin_placeholders}) AND m.receiver_id = %s)
        ORDER BY m.created_at ASC
        """,
        tuple([student_id] + admin_ids + admin_ids + [student_id]),
    )

    messages = cur.fetchall() or []
    for msg in messages:
        enrich_message_payload(msg)

    cur.close()

    return render_template('admin/admin_messages_history.html', student=student, messages=messages)


@app.route('/student/delete-message/<int:message_id>', methods=['POST'])
def student_delete_message(message_id):
    if not is_logged_in() or not is_student():
        return jsonify({'success': False, 'message': 'Not logged in'}), 401

    cur = mysql.connection.cursor()
    cur.execute(
        """
        DELETE FROM messages
        WHERE id = %s
          AND sender_id = %s
        """,
        (message_id, session['user_id'])
    )
    deleted_rows = cur.rowcount
    mysql.connection.commit()
    cur.close()

    if deleted_rows == 0:
        return jsonify({'success': False, 'message': 'Message not found or cannot be deleted'}), 404
    return jsonify({'success': True, 'message_id': message_id})


@app.route('/student/profile')
def student_profile():
    if not is_logged_in() or not is_student():
        return redirect(url_for('student_login'))

    ensure_user_profile_photo_column()
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM users WHERE id = %s", (session['user_id'],))
    student = cur.fetchone()
    cur.close()

    profile_photo_url = student_profile_photo_url((student or {}).get('profile_photo_path'))
    return render_template(
        'student/student_profile.html',
        student=student,
        profile_photo_url=profile_photo_url,
    )


@app.route('/student/profile-photo', methods=['POST'])
def student_upload_profile_photo():
    if not is_logged_in() or not is_student():
        return redirect(url_for('student_login'))

    ensure_user_profile_photo_column()
    file = request.files.get('profile_photo')
    if not file or not file.filename:
        flash('Please choose an image file to upload.', 'warning')
        return redirect(url_for('student_profile'))

    cur = mysql.connection.cursor()
    cur.execute("SELECT profile_photo_path FROM users WHERE id = %s AND role = 'student'", (session['user_id'],))
    row = cur.fetchone()
    old_path = (row or {}).get('profile_photo_path') if row else None

    rel, err = save_student_profile_photo(file, session['user_id'])
    if err:
        cur.close()
        flash(err, 'danger')
        return redirect(url_for('student_profile'))
    if not rel:
        cur.close()
        flash('Could not upload profile photo.', 'danger')
        return redirect(url_for('student_profile'))

    cur.execute(
        "UPDATE users SET profile_photo_path = %s WHERE id = %s",
        (rel, session['user_id']),
    )
    mysql.connection.commit()
    cur.close()

    if old_path:
        _remove_profile_photo_file(old_path)

    flash('Profile photo updated.', 'success')
    return redirect(url_for('student_profile'))


@app.route('/admin/profile-photo', methods=['POST'])
def admin_upload_profile_photo():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_user_profile_photo_column()
    file = request.files.get('profile_photo')
    if not file or not file.filename:
        flash('Please choose an image file to upload.', 'warning')
        return redirect(url_for('admin_profile'))

    cur = mysql.connection.cursor()
    cur.execute("SELECT profile_photo_path FROM users WHERE id = %s AND role = 'admin'", (session['user_id'],))
    row = cur.fetchone()
    old_path = (row or {}).get('profile_photo_path') if row else None

    rel, err = save_student_profile_photo(file, session['user_id'])
    if err:
        cur.close()
        flash(err, 'danger')
        return redirect(url_for('admin_profile'))
    if not rel:
        cur.close()
        flash('Could not upload profile photo.', 'danger')
        return redirect(url_for('admin_profile'))

    cur.execute(
        "UPDATE users SET profile_photo_path = %s WHERE id = %s",
        (rel, session['user_id']),
    )
    mysql.connection.commit()
    cur.close()

    if old_path:
        _remove_profile_photo_file(old_path)

    flash('Profile photo updated.', 'success')
    return redirect(url_for('admin_profile'))


@app.route('/student/update-profile', methods=['POST'])
def update_student_profile():
    if not is_logged_in() or not is_student():
        return redirect(url_for('student_login'))

    email = request.form.get('email')
    username = request.form.get('username')
    course = request.form.get('course')
    year_level = request.form.get('year_level')

    cur = mysql.connection.cursor()
    # Check for duplicate email (exclude current user)
    cur.execute("SELECT id FROM users WHERE email = %s AND id != %s", (email, session['user_id']))
    if cur.fetchone():
        cur.close()
        flash('The email address is already in use by another account.', 'danger')
        return redirect(url_for('student_profile'))

    # Check for duplicate username (exclude current user) if provided
    if username:
        cur.execute("SELECT id FROM users WHERE username = %s AND id != %s", (username, session['user_id']))
        if cur.fetchone():
            cur.close()
            flash('The username is already taken. Please choose a different username.', 'danger')
            return redirect(url_for('student_profile'))
    try:
        cur.execute("""
            UPDATE users 
            SET email = %s, course = %s, year_level = %s, username = %s
            WHERE id = %s
        """, (email, course, year_level, username, session['user_id']))
        mysql.connection.commit()
    except Exception as e:
        # handle any unexpected integrity/db errors gracefully
        cur.close()
        flash('Could not update profile: {}'.format(str(e)), 'danger')
        return redirect(url_for('student_profile'))
    cur.close()

    # Update session data
    session['email'] = email
    session['course'] = course
    session['year_level'] = year_level

    flash('Profile updated successfully!', 'success')
    return redirect(url_for('student_profile'))


# Add backward compatibility route
@app.route('/student/private-message')
def private_message():
    # Redirect to the new chat interface for backward compatibility
    flash('The private message feature has been moved to the chat system.', 'info')
    return redirect(url_for('student_messages'))


@app.route('/student/report-complaint', methods=['GET', 'POST'])
def report_complaint():
    if not is_logged_in() or not is_student():
        return redirect(url_for('student_login'))

    cur = mysql.connection.cursor()

    if request.method == 'POST':
        category_id = request.form['category']
        incident_date = request.form['incident_date']
        incident_time = request.form['incident_time']
        location = request.form['location']
        description = request.form['description']

        validation_result = analyze_complaint_text(description)
        submission_description = validation_result.get('rewritten_complaint') or description
        if not validation_result['is_valid']:
            cur.execute("SELECT * FROM complaint_categories")
            categories = cur.fetchall()
            cur.close()
            flash('Your complaint needs revision before it can be submitted. Please review the checklist and click the rewrite button to improve it.', 'warning')
            return render_template(
                'student/report_complaint.html',
                categories=categories,
                rewritten_suggestion=validation_result['rewritten_text'],
                moderation_notice='Please review the AI validation checklist and rewrite the complaint into a formal, respectful, and factual format.',
                validation_result=validation_result,
                form_data={
                    'category': category_id,
                    'incident_date': incident_date,
                    'incident_time': incident_time,
                    'location': location,
                    'description': description
                }
            )

        photo_path = None
        if 'photo' in request.files:
            file = request.files['photo']
            if file and file.filename != '' and allowed_file(file.filename):
                filename = secure_filename(file.filename)
                filename = f"{session['user_id']}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{filename}"
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                photo_path = filename

        # Snapshot the student's current academic info at time of filing,
        # along with the active academic calendar period (if any).
        ensure_complaint_snapshot_columns()
        ensure_academic_calendar_table()
        cur.execute("SELECT course, year_level, status FROM users WHERE id = %s", (session['user_id'],))
        student_row = cur.fetchone() or {}
        course_at_filing = student_row.get('course')
        year_level_at_filing = student_row.get('year_level')

        active_period = get_active_academic_period()
        academic_year_at_filing = active_period['academic_year'] if active_period else None
        semester_at_filing = active_period['semester'] if active_period else None

        cur.execute(
            "INSERT INTO complaints (student_id, category_id, incident_date, incident_time, location, description, photo_path, "
            "course_at_filing, year_level_at_filing, semester_at_filing, academic_year_at_filing) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (session['user_id'], category_id, incident_date, incident_time, location, submission_description, photo_path,
             course_at_filing, year_level_at_filing, semester_at_filing, academic_year_at_filing)
        )
        mysql.connection.commit()

        complaint_id = cur.lastrowid
        cur.close()

        flash(f'Complaint submitted successfully! Your Complaint ID is: {complaint_id}', 'success')
        return redirect(url_for('previous_reports'))

    cur.execute("SELECT * FROM complaint_categories")
    categories = cur.fetchall()
    cur.close()

    return render_template('student/report_complaint.html', categories=categories)


@app.route('/student/rewrite-description', methods=['POST'])
def student_rewrite_description():
    if not is_logged_in() or not is_student():
        return jsonify({'success': False, 'message': 'Not logged in'}), 401

    data = request.get_json(silent=True) or {}
    text = (data.get('text') or '').strip()
    if not text:
        return jsonify({'success': False, 'message': 'Description cannot be empty'}), 400

    try:
        validation_result = analyze_complaint_text(text)
        rewritten = validation_result.get('rewritten_complaint') or validation_result.get('rewritten_text') or rewrite_to_formal_text(text)
        if rewritten == text:
            rewritten = rewrite_to_formal_text(text)

        return jsonify({
            'success': True,
            'rewritten_text': rewritten,
            'analysis': validation_result,
        })
    except Exception as e:
        app.logger.error(f"Rewrite error: {str(e)}")
        return jsonify({'success': False, 'message': f'Rewrite service unavailable: {str(e)}'}), 500


@app.route('/student/previous-reports')
def previous_reports():
    if not is_logged_in() or not is_student():
        return redirect(url_for('student_login'))

    touch_student_complaint_activity_seen(session['user_id'])

    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT c.id, cc.name as category, c.status, c.created_at 
        FROM complaints c 
        JOIN complaint_categories cc ON c.category_id = cc.id 
        WHERE c.student_id = %s 
        ORDER BY c.created_at DESC
    """, (session['user_id'],))
    complaints = cur.fetchall()
    cur.close()

    return render_template('student/previous_reports.html', complaints=complaints)


@app.route('/student/complaint-details/<int:complaint_id>')
def complaint_details(complaint_id):
    if not is_logged_in() or not is_student():
        return redirect(url_for('student_login'))

    touch_student_complaint_activity_seen(session['user_id'])

    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT c.*, cc.name as category_name, u.full_name, u.student_id
        FROM complaints c 
        JOIN complaint_categories cc ON c.category_id = cc.id 
        JOIN users u ON c.student_id = u.id 
        WHERE c.id = %s AND c.student_id = %s
    """, (complaint_id, session['user_id']))
    complaint = cur.fetchone()

    if complaint:
        cur.execute("""
            SELECT ar.*, u.full_name as admin_name 
            FROM admin_responses ar 
            JOIN users u ON ar.admin_id = u.id 
            WHERE ar.complaint_id = %s 
            ORDER BY ar.created_at
        """, (complaint_id,))
        responses = cur.fetchall()
    else:
        responses = []

    cur.close()

    if not complaint:
        flash('Complaint not found or access denied', 'danger')
        return redirect(url_for('previous_reports'))

    return render_template('student/complaint_details.html', complaint=complaint, responses=responses)


@app.route('/student/feedback', methods=['GET', 'POST'])
def feedback():
    if not is_logged_in() or not is_student():
        return redirect(url_for('student_login'))

    cur = mysql.connection.cursor()

    if request.method == 'POST':
        complaint_id = request.form['complaint_id']
        rating = request.form['rating']
        comment = request.form['comment']

        # Only allow feedback for this student's solved complaints.
        cur.execute(
            """
            SELECT id
            FROM complaints
            WHERE id = %s
              AND student_id = %s
              AND status = 'Solved'
            LIMIT 1
            """,
            (complaint_id, session['user_id']),
        )
        complaint_row = cur.fetchone()
        if not complaint_row:
            flash('Invalid complaint selected for feedback.', 'danger')
            cur.close()
            return redirect(url_for('feedback'))

        cur.execute(
            "SELECT id FROM feedback WHERE complaint_id = %s AND student_id = %s LIMIT 1",
            (complaint_id, session['user_id']),
        )
        existing_feedback = cur.fetchone()

        if existing_feedback:
            flash('Feedback already submitted for this complaint', 'danger')
        else:
            cur.execute(
                "INSERT INTO feedback (student_id, complaint_id, rating, comment) VALUES (%s, %s, %s, %s)",
                (session['user_id'], complaint_id, rating, comment)
            )
            mysql.connection.commit()
            flash('Feedback submitted successfully!', 'success')

        return redirect(url_for('feedback'))

    cur.execute("""
        SELECT c.id, cc.name as category, c.created_at 
        FROM complaints c 
        JOIN complaint_categories cc ON c.category_id = cc.id 
        LEFT JOIN feedback f ON f.complaint_id = c.id AND f.student_id = c.student_id
        WHERE c.student_id = %s
          AND c.status = 'Solved'
          AND f.id IS NULL
        ORDER BY c.created_at DESC
    """, (session['user_id'],))
    solved_complaints = cur.fetchall()

    cur.execute(
        """
        SELECT
            f.id,
            f.complaint_id,
            f.rating,
            f.comment,
            f.created_at,
            cc.name AS category
        FROM feedback f
        JOIN complaints c ON c.id = f.complaint_id
        JOIN complaint_categories cc ON cc.id = c.category_id
        WHERE f.student_id = %s
        ORDER BY f.created_at DESC
        """,
        (session['user_id'],),
    )
    feedback_history = cur.fetchall()

    cur.execute(
        """
        SELECT COUNT(*) AS n
        FROM complaints
        WHERE student_id = %s AND status = 'Solved'
        """,
        (session['user_id'],),
    )
    solved_total = int((cur.fetchone() or {}).get('n') or 0)
    cur.close()

    feedback_given_count = len(feedback_history)
    feedback_rate = int(round((feedback_given_count / solved_total) * 100)) if solved_total > 0 else 0
    feedback_allowed = len(solved_complaints) > 0

    return render_template(
        'student/feedback.html',
        feedback_allowed=feedback_allowed,
        solved_complaints=solved_complaints,
        feedback_history=feedback_history,
        solved_total=solved_total,
        feedback_given_count=feedback_given_count,
        feedback_rate=feedback_rate,
    )


# Admin Dashboard and Features
@app.route('/admin/dashboard')
def admin_dashboard():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    cur = mysql.connection.cursor()
    ensure_announcements_and_notifications()
    _notification_ensure_row(cur, session['user_id'])
    cur.execute(
        """
        SELECT admin_complaints_inbox_seen_at, admin_feedback_seen_at
        FROM user_dashboard_notifications
        WHERE user_id = %s
        LIMIT 1
        """,
        (session['user_id'],),
    )
    admin_seen = cur.fetchone() or {}
    complaints_seen_at = admin_seen.get('admin_complaints_inbox_seen_at')
    complaints_seen_s = complaints_seen_at.strftime(
        '%Y-%m-%d %H:%M:%S') if complaints_seen_at else '1970-01-01 00:00:00'

    cur.execute("SELECT COUNT(*) as total FROM users WHERE role = 'student'")
    total_students = cur.fetchone()['total']

    cur.execute(
        """
        SELECT COUNT(*) AS total,
               COALESCE(SUM(status = 'Pending'), 0) AS pending,
               COALESCE(SUM(status = 'In Progress'), 0) AS in_progress,
               COALESCE(SUM(status = 'Solved'), 0) AS solved,
               COALESCE(SUM(status = 'Rejected'), 0) AS rejected
        FROM complaints
        """
    )
    cstats = cur.fetchone() or {}
    total_complaints = int(cstats.get('total') or 0)
    pending_complaints = int(cstats.get('pending') or 0)
    in_progress_complaints = int(cstats.get('in_progress') or 0)
    solved_complaints = int(cstats.get('solved') or 0)
    rejected_complaints = int(cstats.get('rejected') or 0)

    # Get today's complaints (simplified query)
    cur.execute("SELECT COUNT(*) as total FROM complaints WHERE DATE(created_at) = CURDATE()")
    today_complaints_result = cur.fetchone()
    today_complaints = today_complaints_result['total'] if today_complaints_result else 0

    # Get unread messages count from students (simplified)
    cur.execute("""
        SELECT COUNT(*) as total 
        FROM messages 
        WHERE receiver_id = %s 
          AND is_read = FALSE
    """, (session['user_id'],))
    unread_messages_result = cur.fetchone()
    unread_messages = unread_messages_result['total'] if unread_messages_result else 0

    cur.execute("SELECT COUNT(*) AS total, AVG(rating) AS avg_rating FROM feedback")
    fb = cur.fetchone() or {}
    total_feedback = int(fb.get('total') or 0)
    avg_feedback_rating = round(fb['avg_rating'], 1) if fb.get('avg_rating') is not None else 0

    # Get recent complaints
    cur.execute("""
        SELECT c.id, c.created_at, cc.name as category, u.full_name, u.student_id, c.status,
               CASE WHEN c.created_at > %s THEN 1 ELSE 0 END AS is_new_source
        FROM complaints c 
        JOIN complaint_categories cc ON c.category_id = cc.id 
        JOIN users u ON c.student_id = u.id 
        ORDER BY is_new_source DESC, c.created_at DESC 
        LIMIT 5
    """, (complaints_seen_s,))
    recent_complaints = cur.fetchall()

    # Get recent student messages (simplified)
    try:
        cur.execute("""
            SELECT m.*, u.full_name as sender_name, u.student_id
            FROM messages m 
            JOIN users u ON m.sender_id = u.id 
            WHERE m.receiver_id = %s 
              AND u.role = 'student'
            ORDER BY m.created_at DESC 
            LIMIT 5
        """, (session['user_id'],))
        recent_messages = cur.fetchall()
    except Exception as e:
        # If there's an error, use a simpler query
        cur.execute("""
            SELECT m.*, u.full_name as sender_name, u.student_id
            FROM messages m 
            JOIN users u ON m.sender_id = u.id 
            WHERE m.receiver_id = %s 
            ORDER BY m.created_at DESC 
            LIMIT 5
        """, (session['user_id'],))
        recent_messages = cur.fetchall()

    qa_badges = admin_quick_action_badges(cur, session['user_id'])
    admin_notifications, admin_notification_total = build_admin_notifications(
        cur, session['user_id'], unread_messages, qa_badges
    )

    cur.close()

    # Set placeholder values for missing stats
    response_rate = 85.5
    avg_response_time = 24

    return render_template(
        'admin/admin_dashboard.html',
        total_students=total_students,
        total_complaints=total_complaints,
        pending_complaints=pending_complaints,
        in_progress_complaints=in_progress_complaints,
        solved_complaints=solved_complaints,
        rejected_complaints=rejected_complaints,
        today_complaints=today_complaints,
        unread_messages=unread_messages,
        total_feedback=total_feedback,
        avg_feedback_rating=avg_feedback_rating,
        recent_complaints=recent_complaints,
        recent_messages=recent_messages,
        response_rate=response_rate,
        avg_response_time=avg_response_time,
        qa_new_pending_complaints=qa_badges['new_pending_complaints'],
        qa_new_feedback_items=qa_badges['new_feedback_items'],
        notification_items=admin_notifications,
        notification_total=admin_notification_total,
    )


@app.route('/admin/profile')
def admin_profile():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_user_profile_photo_column()
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM users WHERE id = %s", (session['user_id'],))
    admin = cur.fetchone()
    cur.close()

    profile_photo_url = student_profile_photo_url((admin or {}).get('profile_photo_path'))
    return render_template(
        'admin/admin_profile.html',
        admin=admin,
        profile_photo_url=profile_photo_url,
    )


@app.route('/admin/update-profile', methods=['POST'])
def update_admin_profile():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    email = request.form.get('email')

    cur = mysql.connection.cursor()
    cur.execute("""
        UPDATE users
        SET email = %s
        WHERE id = %s
    """, (email, session['user_id']))
    mysql.connection.commit()
    cur.close()

    session['email'] = email
    flash('Admin profile updated successfully!', 'success')
    return redirect(url_for('admin_profile'))


@app.route('/admin/feedback')
def admin_feedback():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    cur = mysql.connection.cursor()
    ensure_announcements_and_notifications()
    _notification_ensure_row(cur, session['user_id'])
    cur.execute(
        "SELECT admin_feedback_seen_at FROM user_dashboard_notifications WHERE user_id = %s LIMIT 1",
        (session['user_id'],),
    )
    feedback_seen_row = cur.fetchone() or {}
    feedback_seen_at = feedback_seen_row.get('admin_feedback_seen_at')
    feedback_seen_s = feedback_seen_at.strftime('%Y-%m-%d %H:%M:%S') if feedback_seen_at else '1970-01-01 00:00:00'

    # Get all feedback with student and complaint details
    cur.execute("""
        SELECT f.*, 
               u.full_name as student_name, 
               u.student_id,
               c.id as complaint_id,
               cc.name as category_name,
               c.description as complaint_description,
               f.created_at as feedback_date,
               CASE WHEN f.created_at > %s THEN 1 ELSE 0 END AS is_new_source
        FROM feedback f
        JOIN users u ON f.student_id = u.id
        JOIN complaints c ON f.complaint_id = c.id
        JOIN complaint_categories cc ON c.category_id = cc.id
        ORDER BY is_new_source DESC, f.created_at DESC
    """, (feedback_seen_s,))
    feedbacks = cur.fetchall()

    # Calculate statistics
    cur.execute("SELECT COUNT(*) as total FROM feedback")
    total_feedback = cur.fetchone()['total']

    cur.execute("SELECT AVG(rating) as avg_rating FROM feedback")
    avg_rating_result = cur.fetchone()
    avg_rating = round(avg_rating_result['avg_rating'], 2) if avg_rating_result['avg_rating'] else 0

    # Get rating distribution
    cur.execute("""
        SELECT rating, COUNT(*) as count 
        FROM feedback 
        GROUP BY rating 
        ORDER BY rating DESC
    """)
    rating_distribution = cur.fetchall()

    # Mark feedback inbox as seen after building the list.
    touch_admin_feedback_seen(session['user_id'])

    cur.close()

    return render_template('admin/admin_feedback.html',
                           feedbacks=feedbacks,
                           total_feedback=total_feedback,
                           avg_rating=avg_rating,
                           rating_distribution=rating_distribution)


@app.route('/admin/messages')
def admin_messages():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_message_attachment_columns()
    cur = mysql.connection.cursor()

    cur.execute("SELECT id FROM users WHERE role = 'admin'")
    admin_rows = cur.fetchall() or []
    admin_ids = [row['id'] for row in admin_rows]
    if not admin_ids:
        cur.close()
        flash('No admin accounts found in the database.', 'danger')
        return render_template('admin/admin_messages.html', selected_student=None, chat_messages=[])
    admin_placeholders = ','.join(['%s'] * len(admin_ids))

    student_id = request.args.get('student_id')
    search_name = (request.args.get('search_name') or '').strip()
    search_id = (request.args.get('search_id') or '').strip()
    selected_student = None
    chat_messages = []
    conversations = []

    if student_id:
        cur.execute("SELECT id, full_name, student_id FROM users WHERE id = %s AND role = 'student'", (student_id,))
        selected_student = cur.fetchone()

        if selected_student:
            # Mark messages as seen when admin views specific student messages
            touch_admin_messages_seen(session['user_id'])

            cur.execute(
                f"""
                SELECT m.*,
                       CASE
                           WHEN m.sender_id = %s THEN 'sent'
                           ELSE 'received'
                       END as message_type,
                       CASE
                           WHEN m.sender_id = %s THEN 'You'
                           ELSE u.full_name
                       END as display_name
                FROM messages m
                LEFT JOIN users u ON m.sender_id = u.id
                WHERE (m.sender_id = %s AND m.receiver_id IN ({admin_placeholders}))
                   OR (m.sender_id IN ({admin_placeholders}) AND m.receiver_id = %s)
                ORDER BY m.created_at ASC
                """,
                tuple([session['user_id'], session['user_id'], student_id] + admin_ids + admin_ids + [student_id]),
            )

            chat_messages = cur.fetchall()
            for msg in chat_messages:
                enrich_message_payload(msg)

            cur.execute(
                f"""
                UPDATE messages
                SET is_read = TRUE
                WHERE sender_id = %s
                  AND receiver_id IN ({admin_placeholders})
                  AND is_read = FALSE
                """,
                tuple([student_id] + admin_ids),
            )
            mysql.connection.commit()

    else:
        # List students who have exchanged messages with ANY admin.
        # Apply server-side filtering via search_name/search_id.
        query = f"""
            SELECT
                u.id as student_id,
                u.full_name as student_name,
                u.student_id as student_number,
                (
                    SELECT MAX(m3.created_at)
                    FROM messages m3
                    WHERE (m3.sender_id = u.id AND m3.receiver_id IN ({admin_placeholders}))
                       OR (m3.sender_id IN ({admin_placeholders}) AND m3.receiver_id = u.id)
                ) as last_message_time,
                (
                    SELECT COUNT(*)
                    FROM messages m4
                    WHERE m4.sender_id = u.id
                      AND m4.receiver_id IN ({admin_placeholders})
                      AND m4.is_read = FALSE
                ) as unread_from_student
            FROM users u
            WHERE u.role = 'student'
              AND EXISTS (
                    SELECT 1
                    FROM messages m
                    WHERE (m.sender_id = u.id AND m.receiver_id IN ({admin_placeholders}))
                       OR (m.sender_id IN ({admin_placeholders}) AND m.receiver_id = u.id)
              )
        """
        # admin_placeholders appears 5 times in the query above:
        # - last_message_time: 2 occurrences
        # - unread_from_student: 1 occurrence
        # - EXISTS: 2 occurrences
        # Total = 5 * len(admin_ids) parameters.
        params = list(admin_ids) * 5

        if search_name:
            query += " AND LOWER(u.full_name) LIKE LOWER(%s)"
            params.append(f"%{search_name}%")
        if search_id:
            query += " AND LOWER(u.student_id) LIKE LOWER(%s)"
            params.append(f"%{search_id}%")

        query += " ORDER BY last_message_time DESC, u.full_name ASC"

        cur.execute(query, tuple(params))

        conversations = list(cur.fetchall())
        # Ensure latest conversation appears first, regardless of SQL ordering quirks.
        conversations.sort(key=lambda c: c.get('student_name') or '')
        conversations.sort(
            key=lambda c: c.get('last_message_time') or datetime.min,
            reverse=True,
        )
        for conv in conversations:
            conv['is_read'] = not (int(conv.get('unread_from_student') or 0) > 0)

    cur.close()

    return render_template(
        'admin/admin_messages.html',
        selected_student=selected_student,
        chat_messages=chat_messages,
        conversations=conversations,
    )


@app.route('/student/notifications/mark-read', methods=['POST'])
def student_notifications_mark_read():
    if not is_logged_in() or not is_student():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    data = request.get_json(silent=True) or {}
    if data.get('announcements'):
        cur = mysql.connection.cursor()
        try:
            cur.execute('SELECT COALESCE(MAX(id), 0) AS mx FROM announcements')
            row = cur.fetchone() or {}
            mx = int(row.get('mx') or 0)
        finally:
            cur.close()
        mark_student_announcements_seen(session['user_id'], mx)

    if data.get('messages'):
        cur = mysql.connection.cursor()
        try:
            cur.execute(
                """
                UPDATE messages
                SET is_read = TRUE
                WHERE receiver_id = %s AND is_read = FALSE
                """,
                (session['user_id'],),
            )
            mysql.connection.commit()
        except Exception:
            mysql.connection.rollback()
            app.logger.exception('student message notification mark-read failed')
        finally:
            cur.close()

        # Mark student messages as seen
        touch_student_messages_seen(session['user_id'])

    # Mark complaint activity as read
    if data.get('complaint_updates'):
        touch_student_complaint_activity_seen(session['user_id'])

    return jsonify({'success': True})


@app.route('/admin/notifications/mark-read', methods=['POST'])
def admin_notifications_mark_read():
    if not is_logged_in() or not is_admin():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    data = request.get_json(silent=True) or {}

    if data.get('messages'):
        cur = mysql.connection.cursor()
        try:
            cur.execute(
                """
                UPDATE messages
                SET is_read = TRUE
                WHERE receiver_id = %s AND is_read = FALSE
                """,
                (session['user_id'],),
            )
            mysql.connection.commit()
        except Exception:
            mysql.connection.rollback()
            app.logger.exception('admin message notification mark-read failed')
        finally:
            cur.close()

        # Mark admin messages as seen
        touch_admin_messages_seen(session['user_id'])

    if data.get('pending_complaints'):
        touch_admin_complaints_inbox_seen(session['user_id'])

    if data.get('feedback_items'):
        touch_admin_feedback_seen(session['user_id'])

    return jsonify({'success': True})


@app.route('/admin/api/search-students', methods=['GET'])
def admin_api_search_students():
    if not is_logged_in() or not is_admin():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
    q = (request.args.get('q') or '').strip()
    if len(q) < 2:
        return jsonify({'success': True, 'students': []})
    like = f'%{q}%'
    cur = mysql.connection.cursor()
    admin_id = session['user_id']
    cur.execute(
        """
        SELECT id, full_name, student_id, username,
               (
                 SELECT COUNT(*)
                 FROM messages m
                 WHERE m.sender_id = users.id
                   AND m.receiver_id = %s
                   AND m.is_read = FALSE
               ) AS unread_count
        FROM users
        WHERE role = 'student'
          AND (
              LOWER(full_name) LIKE LOWER(%s)
              OR LOWER(student_id) LIKE LOWER(%s)
              OR LOWER(username) LIKE LOWER(%s)
              OR LOWER(email) LIKE LOWER(%s)
          )
        ORDER BY (unread_count > 0) DESC, full_name ASC
        LIMIT 30
        """,
        (admin_id, like, like, like, like),
    )
    students = cur.fetchall()
    cur.close()
    return jsonify({'success': True, 'students': students})


@app.route('/admin/api/all-students', methods=['GET'])
def admin_api_all_students():
    """API endpoint to get all students for admin messages."""
    try:
        if not is_logged_in() or not is_admin():
            return jsonify({'success': False, 'message': 'Unauthorized'}), 401

        cur = mysql.connection.cursor()

        admin_id = session['user_id']

        # Get students with message counts
        cur.execute(
            """
            SELECT id, full_name, student_id, username
            FROM users
            WHERE role = 'student'
            ORDER BY full_name ASC
            """
        )
        students = cur.fetchall()

        # Get message counts for each student
        result = []
        for student in students:
            # Count messages for this student
            cur.execute(
                """
                SELECT COUNT(*) as count, MAX(created_at) as last_time
                FROM messages
                WHERE (sender_id = %s OR receiver_id = %s)
                """,
                (student['id'], student['id'])
            )
            message_data = cur.fetchone()

            cur.execute(
                """
                SELECT COUNT(*) AS unread_count, MAX(created_at) AS unread_latest
                FROM messages
                WHERE sender_id = %s
                  AND receiver_id = %s
                  AND is_read = FALSE
                """,
                (student['id'], admin_id)
            )
            unread_data = cur.fetchone()
            unread_count = int(unread_data['unread_count'] if unread_data else 0)

            result.append({
                'id': student['id'],
                'full_name': student['full_name'] or '',
                'student_id': student['student_id'] or '',
                'username': student['username'] or '',
                'last_message_time': message_data['last_time'].strftime('%Y-%m-%d %H:%M') if message_data[
                    'last_time'] else None,
                'message_count': message_data['count'] or 0,
                'unread_count': unread_count,
                'has_unread': unread_count > 0,
                'unread_latest': unread_data['unread_latest'].strftime(
                    '%Y-%m-%d %H:%M:%S') if unread_data and unread_data.get('unread_latest') else None,
            })

        result = sorted(
            result,
            key=lambda row: (
                row.get('has_unread', False),
                row.get('unread_latest') or '',
                row.get('last_message_time') or '',
            ),
            reverse=True,
        )

        cur.close()

        return jsonify({'success': True, 'students': result})

    except Exception as e:
        print(f"Error in admin_api_all_students: {e}")
        return jsonify({'success': False, 'message': f'Server error: {str(e)}'}), 500


@app.route('/admin/api/mark-messages-read', methods=['POST'])
def admin_api_mark_messages_read():
    """API endpoint to mark messages as read when admin views student."""
    if not is_logged_in() or not is_admin():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    data = request.get_json()
    if not data or 'student_id' not in data:
        return jsonify({'success': False, 'message': 'Student ID required'}), 400

    student_id = data['student_id']
    admin_id = session.get('user_id')

    cur = mysql.connection.cursor()

    # Mark all messages between admin and this student as read
    cur.execute(
        """
        UPDATE messages 
        SET is_read = 1 
        WHERE ((sender_id = %s AND receiver_id = %s) OR (sender_id = %s AND receiver_id = %s))
        AND is_read = 0
        """,
        (student_id, admin_id, admin_id, student_id)
    )

    mysql.connection.commit()
    cur.close()

    return jsonify({'success': True, 'message': 'Messages marked as read'})


@app.route('/admin/api/conversations', methods=['GET'])
def admin_api_conversations():
    """API endpoint to get list of students with whom the admin has conversations."""
    if not is_logged_in() or not is_admin():
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    cur = mysql.connection.cursor()

    # Get all admin IDs
    cur.execute("SELECT id FROM users WHERE role = 'admin'")
    admin_rows = cur.fetchall() or []
    admin_ids = [row['id'] for row in admin_rows]
    if not admin_ids:
        cur.close()
        return jsonify({'success': True, 'conversations': []})

    admin_placeholders = ','.join(['%s'] * len(admin_ids))

    # Get distinct students who have exchanged messages with any admin
    query = f"""
        SELECT DISTINCT u.id, u.full_name, u.student_id,
               (SELECT MAX(m.created_at) FROM messages m
                WHERE (m.sender_id = u.id AND m.receiver_id IN ({admin_placeholders}))
                   OR (m.sender_id IN ({admin_placeholders}) AND m.receiver_id = u.id)
               ) AS last_message_time
        FROM users u
        INNER JOIN messages m ON (m.sender_id = u.id OR m.receiver_id = u.id)
        WHERE u.role = 'student'
          AND (m.sender_id IN ({admin_placeholders}) OR m.receiver_id IN ({admin_placeholders}))
        ORDER BY last_message_time DESC, u.full_name ASC
        """
    cur.execute(query, tuple(admin_ids * 3))
    conversations = cur.fetchall()
    cur.close()

    # Format the response
    result = []
    for conv in conversations:
        result.append({
            'id': conv['id'],
            'full_name': conv['full_name'],
            'student_id': conv['student_id'] or '',
            'last_message_time': conv['last_message_time'].strftime('%Y-%m-%d %H:%M') if conv.get(
                'last_message_time') else None,
        })

    return jsonify({'success': True, 'conversations': result})


@app.route('/admin/student-details/<int:student_id>')
def student_details(student_id):
    """Admin view of a specific student's profile and activity."""
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    cur = mysql.connection.cursor()

    # Get student info
    cur.execute(
        "SELECT id, username, email, full_name, student_id, course, year_level, created_at, profile_photo_path "
        "FROM users WHERE id = %s AND role = 'student'",
        (student_id,),
    )
    student = cur.fetchone()

    if not student:
        cur.close()
        flash('Student not found.', 'danger')
        return redirect(url_for('manage_students'))

    # Get student's complaints
    cur.execute(
        """
        SELECT c.id, c.status, c.created_at, cc.name as category
        FROM complaints c
        JOIN complaint_categories cc ON c.category_id = cc.id
        WHERE c.student_id = %s
        ORDER BY c.created_at DESC
        """,
        (student_id,),
    )
    complaints = cur.fetchall()

    # Get student's feedback
    cur.execute(
        """
        SELECT f.id, f.rating, f.comment, f.created_at, c.id as complaint_id
        FROM feedback f
        JOIN complaints c ON f.complaint_id = c.id
        WHERE f.student_id = %s
        ORDER BY f.created_at DESC
        """,
        (student_id,),
    )
    feedbacks = cur.fetchall()

    # Get message count
    cur.execute(
        "SELECT COUNT(*) as total FROM messages WHERE sender_id = %s OR receiver_id = %s",
        (student_id, student_id),
    )
    message_count = cur.fetchone()['total']

    # Calculate complaint statistics
    complaint_stats = {
        'total': len(complaints),
        'pending': len([c for c in complaints if c['status'] == 'Pending']),
        'in_progress': len([c for c in complaints if c['status'] == 'In Progress']),
        'solved': len([c for c in complaints if c['status'] == 'Solved']),
        'rejected': len([c for c in complaints if c['status'] == 'Rejected'])
    }

    cur.close()

    # Build profile photo URL if exists
    profile_photo_url = ''
    if student.get('profile_photo_path'):
        profile_photo_url = student_profile_photo_url(student['profile_photo_path'])

    return render_template(
        'admin/student_details.html',
        student=student,
        complaints=complaints,
        feedbacks=feedbacks,
        message_count=message_count,
        profile_photo_url=profile_photo_url,
        complaint_stats=complaint_stats,
    )


@app.route('/admin/edit-student/<int:student_id>', methods=['POST'])
def admin_edit_student(student_id):
    """Admin edit student information."""
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    cur = mysql.connection.cursor()

    # Get current student info
    cur.execute("SELECT * FROM users WHERE id = %s AND role = 'student'", (student_id,))
    student = cur.fetchone()

    if not student:
        cur.close()
        flash('Student not found.', 'danger')
        return redirect(url_for('manage_students'))

    # Get form data
    full_name = request.form.get('full_name', '').strip()
    username = request.form.get('username', '').strip()
    email = request.form.get('email', '').strip()
    student_id_num = request.form.get('student_id', '').strip()
    course = request.form.get('course', '').strip()

    # Validation
    if not full_name or not username or not email or not student_id_num:
        flash('Full name, username, email, and student ID are required.', 'danger')
        return redirect(url_for('student_details', student_id=student_id))

    # Check if username already exists (excluding current student)
    cur.execute("SELECT id FROM users WHERE username = %s AND id != %s", (username, student_id))
    if cur.fetchone():
        flash('Username already exists.', 'danger')
        return redirect(url_for('student_details', student_id=student_id))

    # Check if email already exists (excluding current student)
    cur.execute("SELECT id FROM users WHERE email = %s AND id != %s", (email, student_id))
    if cur.fetchone():
        flash('Email already exists.', 'danger')
        return redirect(url_for('student_details', student_id=student_id))

    # Check if student ID already exists (excluding current student)
    cur.execute("SELECT id FROM users WHERE student_id = %s AND id != %s", (student_id_num, student_id))
    if cur.fetchone():
        flash('Student ID already exists.', 'danger')
        return redirect(url_for('student_details', student_id=student_id))

    # Update student information
    cur.execute("""
        UPDATE users 
        SET full_name = %s, username = %s, email = %s, student_id = %s, 
            course = %s
        WHERE id = %s AND role = 'student'
    """, (full_name, username, email, student_id_num, course, student_id))

    mysql.connection.commit()
    cur.close()

    flash('Student information updated successfully!', 'success')
    return redirect(url_for('student_details', student_id=student_id))


@app.route('/admin/update-student/<int:student_id>', methods=['POST'])
def update_student(student_id):
    """Update student information via AJAX."""
    if not is_logged_in() or not is_admin():
        return jsonify({'success': False, 'message': 'Unauthorized'})

    cur = mysql.connection.cursor()

    # Get form data
    full_name = request.form.get('full_name', '').strip()
    username = request.form.get('username', '').strip()
    email = request.form.get('email', '').strip()
    student_id_num = request.form.get('student_id', '').strip()
    course = request.form.get('course', '').strip()
    year_level = request.form.get('year_level', '').strip()
    account_status = request.form.get('account_status', 'active').strip()

    # Validation
    if not full_name or not username or not email or not student_id_num:
        return jsonify({'success': False, 'message': 'Full name, username, email, and student ID are required'})

    try:
        # Check if username already exists (excluding current student)
        cur.execute("SELECT id FROM users WHERE username = %s AND id != %s", (username, student_id))
        if cur.fetchone():
            return jsonify({'success': False, 'message': 'Username already exists'})

        # Check if email already exists (excluding current student)
        cur.execute("SELECT id FROM users WHERE email = %s AND id != %s", (email, student_id))
        if cur.fetchone():
            return jsonify({'success': False, 'message': 'Email already exists'})

        # Check if student ID already exists (excluding current student)
        cur.execute("SELECT id FROM users WHERE student_id = %s AND id != %s", (student_id_num, student_id))
        if cur.fetchone():
            return jsonify({'success': False, 'message': 'Student ID already exists'})

        # Update student information
        cur.execute("""
            UPDATE users 
            SET full_name = %s, username = %s, email = %s, student_id = %s, 
                course = %s, year_level = %s, account_status = %s
            WHERE id = %s AND role = 'student'
        """, (full_name, username, email, student_id_num, course, year_level, account_status, student_id))

        mysql.connection.commit()
        cur.close()

        return jsonify({'success': True, 'message': 'Student information updated successfully'})

    except Exception as e:
        print(f"Error updating student: {e}")
        return jsonify({'success': False, 'message': f'Database error: {str(e)}'})


@app.route('/admin/announcements', methods=['GET', 'POST'])
def admin_announcements():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_announcements_and_notifications()

    if request.method == 'POST':
        title = (request.form.get('title') or '').strip()
        body = (request.form.get('body') or '').strip()
        if not title or not body:
            flash('Title and announcement text are required.', 'danger')
            return redirect(url_for('admin_announcements'))
        cur = mysql.connection.cursor()
        cur.execute(
            """
            INSERT INTO announcements (title, body, admin_id)
            VALUES (%s, %s, %s)
            """,
            (title[:240], body, session['user_id']),
        )
        mysql.connection.commit()
        cur.close()
        flash('Announcement posted for all students.', 'success')
        return redirect(url_for('admin_announcements'))

    cur = mysql.connection.cursor()
    cur.execute(
        """
        SELECT a.*, u.full_name AS admin_name
        FROM announcements a
        LEFT JOIN users u ON a.admin_id = u.id
        ORDER BY a.created_at DESC, a.id DESC
        LIMIT 50
        """
    )
    rows = cur.fetchall()
    cur.close()
    for r in rows:
        if r.get('created_at'):
            r['posted_at'] = r['created_at'].strftime('%Y-%m-%d %H:%M')
    return render_template('admin/admin_announcements.html', announcements=rows)


# STUDENT ANNOUNCEMENTS - View all announcements
@app.route('/student/announcements')
def student_announcements():
    if not is_logged_in() or not is_student():
        return redirect(url_for('student_login'))

    ensure_announcements_and_notifications()

    cur = mysql.connection.cursor()
    cur.execute(
        """
        SELECT a.*, u.full_name AS admin_name
        FROM announcements a
        LEFT JOIN users u ON a.admin_id = u.id
        ORDER BY a.created_at DESC, a.id DESC
        """
    )
    rows = cur.fetchall()

    # Mark announcements as seen for this student
    if rows:
        max_id = max(r['id'] for r in rows)
        mark_student_announcements_seen(session['user_id'], max_id)

    cur.close()
    for r in rows:
        if r.get('created_at'):
            r['posted_at'] = r['created_at'].strftime('%Y-%m-%d %H:%M')
    return render_template('student/student_announcements.html', announcements=rows)


# ADD THIS MISSING ROUTE - ADMIN SEND MESSAGE
@app.route('/admin/send-message', methods=['GET', 'POST'])
def admin_send_message():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    if request.method == 'POST':
        student_id = request.form['student_id']
        message = request.form['message']

        cur = mysql.connection.cursor()
        cur.execute(
            "INSERT INTO messages (sender_id, receiver_id, message, is_read) VALUES (%s, %s, %s, FALSE)",
            (session['user_id'], student_id, message)
        )
        mysql.connection.commit()
        cur.close()

        flash('Message sent successfully!', 'success')
        return redirect(url_for('admin_messages'))

    cur = mysql.connection.cursor()
    cur.execute("SELECT id, full_name, student_id FROM users WHERE role = 'student'")
    students = cur.fetchall()
    cur.close()

    return render_template('admin/admin_send_message.html', students=students)


@app.route('/admin/chat/<int:student_id>')
def admin_chat(student_id):
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_message_attachment_columns()
    cur = mysql.connection.cursor()

    # Get all admin IDs (conversation is student <-> any admin)
    cur.execute("SELECT id FROM users WHERE role = 'admin'")
    admin_rows = cur.fetchall() or []
    admin_ids = [row['id'] for row in admin_rows]
    if not admin_ids:
        cur.close()
        flash('No admin accounts found in the database.', 'danger')
        return redirect(url_for('admin_messages'))
    admin_placeholders = ','.join(['%s'] * len(admin_ids))

    # Get student info
    cur.execute("SELECT id, full_name, student_id FROM users WHERE id = %s AND role = 'student'", (student_id,))
    student = cur.fetchone()

    if not student:
        flash('Student not found', 'danger')
        return redirect(url_for('admin_messages'))

    # Get conversation with this student
    cur.execute(
        f"""
        SELECT m.*,
               CASE
                   WHEN m.sender_id = %s THEN 'sent'
                   ELSE 'received'
               END as message_type,
               CASE
                   WHEN m.sender_id = %s THEN 'You'
                   ELSE u.full_name
               END as display_name
        FROM messages m
        LEFT JOIN users u ON m.sender_id = u.id
        WHERE (m.sender_id = %s AND m.receiver_id IN ({admin_placeholders}))
           OR (m.sender_id IN ({admin_placeholders}) AND m.receiver_id = %s)
        ORDER BY m.created_at ASC
        """,
        tuple([session['user_id'], session['user_id'], student_id] + admin_ids + admin_ids + [student_id]),
    )

    messages = cur.fetchall()
    for msg in messages:
        enrich_message_payload(msg)

    # Mark student's messages as read
    cur.execute(
        f"""
        UPDATE messages
        SET is_read = TRUE
        WHERE sender_id = %s
          AND receiver_id IN ({admin_placeholders})
          AND is_read = FALSE
        """,
        tuple([student_id] + admin_ids),
    )
    mysql.connection.commit()

    # Get student's complaints
    cur.execute(
        """
        SELECT c.id, c.status, c.created_at, cc.name as category
        FROM complaints c
        JOIN complaint_categories cc ON c.category_id = cc.id
        WHERE c.student_id = %s
        ORDER BY c.created_at DESC
        """,
        (student_id,),
    )
    complaints = cur.fetchall()

    cur.close()

    # Use the stable backup template (admin_chat.html in some copies of the project
    # has been duplicated and can trigger Jinja block redefinition errors).
    return render_template('admin/admin_chat_backup.html', student=student, messages=messages, complaints=complaints)


@app.route('/admin/send-message-to-student', methods=['POST'])
def admin_send_message_to_student():
    if not is_logged_in() or not is_admin():
        return jsonify({'success': False, 'message': 'Not logged in'})

    ensure_message_attachment_columns()
    is_json = request.is_json
    data = request.get_json(silent=True) or {} if is_json else {}
    student_id = data.get('student_id') if is_json else request.form.get('student_id')
    message_text = (data.get('message', '') if is_json else request.form.get('message', '')).strip()
    attachment_file = None if is_json else request.files.get('attachment')

    attachment_path = attachment_name = attachment_type = None
    if attachment_file and attachment_file.filename:
        if not allowed_chat_file(attachment_file.filename):
            return jsonify({'success': False, 'message': 'Unsupported file type'})
        attachment_path, attachment_name, attachment_type = save_chat_attachment(attachment_file, session['user_id'])
        if not attachment_path:
            return jsonify({'success': False, 'message': 'Failed to upload file'})

    if not student_id or (not message_text and not attachment_path):
        # allow broadcast with empty student_id
        if not request.form.get('broadcast') and not (is_json and data.get('broadcast')):
            return jsonify({'success': False, 'message': 'Missing data'})

    cur = mysql.connection.cursor()

    # Check if student exists
    cur.execute("SELECT id FROM users WHERE id = %s AND role = 'student'", (student_id,))
    student = cur.fetchone()

    if not student:
        cur.close()
        return jsonify({'success': False, 'message': 'Student not found'})

    # Insert message
    # Handle broadcast (send to all students)
    broadcast = (request.form.get('broadcast') if not is_json else data.get('broadcast'))
    if broadcast:
        cur.execute("SELECT id FROM users WHERE role = 'student'")
        students = cur.fetchall() or []
        if not students:
            cur.close()
            return jsonify({'success': False, 'message': 'No students to broadcast to'})
        rows = []
        for s in students:
            rows.append((session['user_id'], s['id'], message_text, None, attachment_path, attachment_name, attachment_type))
        # Use executemany for efficiency
        cur.executemany("""
            INSERT INTO messages (sender_id, receiver_id, message, is_read, attachment_path, attachment_name, attachment_type)
            VALUES (%s, %s, %s, FALSE, %s, %s, %s)
        """, [(r[0], r[1], r[2], r[4], r[5], r[6]) for r in rows])
        mysql.connection.commit()
        cur.close()
        return jsonify({'success': True, 'message': 'Broadcast sent'} )

    cur.execute("""
        INSERT INTO messages (sender_id, receiver_id, message, is_read, attachment_path, attachment_name, attachment_type) 
        VALUES (%s, %s, %s, FALSE, %s, %s, %s)
    """, (session['user_id'], student_id, message_text, attachment_path, attachment_name, attachment_type))

    mysql.connection.commit()
    message_id = cur.lastrowid

    # Get the inserted message
    cur.execute("""
        SELECT m.*, 'You' as display_name, 'sent' as message_type
        FROM messages m
        WHERE m.id = %s
    """, (message_id,))
    new_message = cur.fetchone()

    cur.close()

    # Format the message for JSON response
    if new_message:
        new_message = enrich_message_payload(new_message)

    return jsonify({'success': True, 'message': new_message})


@app.route('/admin/get-new-messages/<int:student_id>')
def admin_get_new_messages(student_id):
    if not is_logged_in() or not is_admin():
        return jsonify({'success': False, 'messages': []})

    last_message_id = request.args.get('last_id', 0, type=int)

    cur = mysql.connection.cursor()

    cur.execute("SELECT id FROM users WHERE role = 'admin'")
    admin_rows = cur.fetchall() or []
    admin_ids = [row['id'] for row in admin_rows]
    if not admin_ids:
        cur.close()
        return jsonify({'success': False, 'messages': []})
    admin_placeholders = ','.join(['%s'] * len(admin_ids))

    # Get new messages from this student
    cur.execute(f"""
        SELECT m.*, u.full_name as display_name, 'received' as message_type
        FROM messages m
        JOIN users u ON m.sender_id = u.id
        WHERE m.sender_id = %s 
          AND m.receiver_id IN ({admin_placeholders})
          AND m.id > %s
        ORDER BY m.created_at ASC
    """, tuple([student_id] + admin_ids + [last_message_id]))

    new_messages = cur.fetchall()

    # Mark as read
    if new_messages:
        message_ids = [str(msg['id']) for msg in new_messages]
        cur.execute(f"""
            UPDATE messages 
            SET is_read = TRUE 
            WHERE id IN ({','.join(message_ids)})
        """)
        mysql.connection.commit()

    # Format data for JSON
    for msg in new_messages:
        enrich_message_payload(msg)

    cur.close()

    return jsonify({'success': True, 'messages': new_messages})


@app.route('/admin/delete-message/<int:message_id>', methods=['POST'])
def admin_delete_message(message_id):
    if not is_logged_in() or not is_admin():
        return jsonify({'success': False, 'message': 'Not logged in'}), 401

    cur = mysql.connection.cursor()
    cur.execute(
        """
        DELETE FROM messages
        WHERE id = %s
          AND sender_id = %s
          AND sender_id IN (SELECT id FROM users WHERE role = 'admin')
        """,
        (message_id, session['user_id'])
    )
    deleted_rows = cur.rowcount
    mysql.connection.commit()
    cur.close()

    if deleted_rows == 0:
        return jsonify({'success': False, 'message': 'Message not found or cannot be deleted'}), 404
    return jsonify({'success': True, 'message_id': message_id})


@app.route('/admin/manage-students')
def manage_students():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM users WHERE role = 'student' ORDER BY created_at DESC")
    students = cur.fetchall()
    cur.close()

    return render_template('admin/manage_students.html', students=students)


@app.route('/admin/manage-complaints')
def manage_complaints():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    category_filter = request.args.get('category', '')
    status_filter = request.args.get('status', '')

    cur = mysql.connection.cursor()
    ensure_announcements_and_notifications()
    _notification_ensure_row(cur, session['user_id'])
    cur.execute(
        "SELECT admin_complaints_inbox_seen_at FROM user_dashboard_notifications WHERE user_id = %s LIMIT 1",
        (session['user_id'],),
    )
    complaints_seen_row = cur.fetchone() or {}
    complaints_seen_at = complaints_seen_row.get('admin_complaints_inbox_seen_at')
    complaints_seen_s = complaints_seen_at.strftime(
        '%Y-%m-%d %H:%M:%S') if complaints_seen_at else '1970-01-01 00:00:00'

    query = """
        SELECT c.*, cc.name as category_name, u.full_name, u.student_id,
               CASE WHEN c.created_at > %s THEN 1 ELSE 0 END AS is_new_source
        FROM complaints c 
        JOIN complaint_categories cc ON c.category_id = cc.id 
        JOIN users u ON c.student_id = u.id 
        WHERE 1=1
    """
    params = [complaints_seen_s]

    if category_filter:
        query += " AND cc.id = %s"
        params.append(category_filter)

    if status_filter:
        query += " AND c.status = %s"
        params.append(status_filter)

    query += " ORDER BY is_new_source DESC, c.created_at DESC"

    cur.execute(query, params)
    complaints = cur.fetchall()

    cur.execute("SELECT * FROM complaint_categories")
    categories = cur.fetchall()

    # Mark complaints inbox as seen after list is loaded.
    touch_admin_complaints_inbox_seen(session['user_id'])

    cur.close()

    return render_template('admin/manage_complaints.html', complaints=complaints, categories=categories)


@app.route('/admin/complaint-details/<int:complaint_id>', methods=['GET', 'POST'])
def admin_complaint_details(complaint_id):
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_rejected_status_in_complaints()

    cur = mysql.connection.cursor()

    if request.method == 'POST':
        if request.form.get('reopen_complaint'):
            status = 'In Progress'
            response = 'Complaint reopened by admin for further action.'
        else:
            response = request.form['response']
            status = request.form['status']

        cur.execute("UPDATE complaints SET status = %s WHERE id = %s", (status, complaint_id))

        cur.execute(
            "INSERT INTO admin_responses (complaint_id, admin_id, response) VALUES (%s, %s, %s)",
            (complaint_id, session['user_id'], response)
        )

        mysql.connection.commit()
        if request.form.get('reopen_complaint'):
            flash('Complaint reopened successfully!', 'success')
        else:
            flash('Response submitted successfully!', 'success')

    cur.execute("""
        SELECT c.*, cc.name as category_name, u.full_name, u.student_id, u.email
        FROM complaints c 
        JOIN complaint_categories cc ON c.category_id = cc.id 
        JOIN users u ON c.student_id = u.id 
        WHERE c.id = %s
    """, (complaint_id,))
    complaint = cur.fetchone()

    # Store the original database ID before modifying student_id
    original_student_id = complaint['student_id'] if complaint else None

    # Fix student_id if it's empty or just a number (database ID)
    if complaint and (not complaint['student_id'] or str(complaint['student_id']).isdigit()):
        # The student_id field is empty or contains the database ID, use user ID as reference
        user_id = complaint['student_id'] if complaint['student_id'] and str(
            complaint['student_id']).isdigit() else None
        if user_id:
            # Try to get a proper student ID or create a meaningful display
            complaint['student_id'] = f"Student-{user_id}"
        else:
            complaint['student_id'] = "Not Available"

    cur.execute("""
        SELECT ar.*, u.full_name as admin_name 
        FROM admin_responses ar 
        JOIN users u ON ar.admin_id = u.id 
        WHERE ar.complaint_id = %s 
        ORDER BY ar.created_at
    """, (complaint_id,))
    responses = cur.fetchall()

    # Get total complaints count for this student
    cur.execute("""
        SELECT COUNT(*) as total_complaints 
        FROM complaints 
        WHERE student_id = %s
    """, (original_student_id,))
    total_complaints_result = cur.fetchone()
    total_complaints = total_complaints_result['total_complaints'] if total_complaints_result else 0

    cur.close()

    return render_template('admin/admin_complaint_details.html', complaint=complaint, responses=responses,
                           total_complaints=total_complaints)


@app.route('/admin/reports')
def admin_reports():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    period = request.args.get('period', 'monthly')
    section = request.args.get('section', 'complaint')

    # Normalise period — only meaningful for complaint-only view
    if period not in ('weekly', 'monthly', 'quarterly'):
        period = 'monthly'

    cur = mysql.connection.cursor()

    # ── helper: run a period query and tag weekly rows with week_label ──────
    def _fetch_weekly():
        cur.execute("""
            SELECT
                YEAR(created_at)  AS year,
                WEEK(created_at)  AS week,
                MIN(DATE(created_at)) AS start_date,
                MAX(DATE(created_at)) AS end_date,
                COUNT(*)          AS count
            FROM complaints
            GROUP BY YEAR(created_at), WEEK(created_at)
            ORDER BY year DESC, week DESC
            LIMIT 12
        """)
        rows = cur.fetchall()
        for stat in rows:
            if stat.get('start_date'):
                stat['end_date'] = stat['start_date'] + timedelta(days=6)
            if stat.get('week') is not None and stat.get('year') is not None:
                stat['week_label'] = f"Week {stat['week']} {stat['year']}"
        return rows

    def _fetch_monthly():
        cur.execute("""
            SELECT YEAR(created_at) AS year, MONTH(created_at) AS month, COUNT(*) AS count
            FROM complaints
            GROUP BY YEAR(created_at), MONTH(created_at)
            ORDER BY year DESC, month DESC
            LIMIT 12
        """)
        return cur.fetchall()

    def _fetch_quarterly():
        cur.execute("""
            SELECT YEAR(created_at) AS year, QUARTER(created_at) AS quarter, COUNT(*) AS count
            FROM complaints
            GROUP BY YEAR(created_at), QUARTER(created_at)
            ORDER BY year DESC, quarter DESC
            LIMIT 12
        """)
        return cur.fetchall()

    # ── Complaint types (all sections that show complaints) ─────────────────
    cur.execute("""
        SELECT cc.name, COUNT(c.id) AS count
        FROM complaint_categories cc
        LEFT JOIN complaints c ON cc.id = c.category_id
        GROUP BY cc.id, cc.name
        ORDER BY count DESC
    """)
    complaint_types = cur.fetchall()

    # ── Period stats ─────────────────────────────────────────────────────────
    complaint_stats = None  # used by complaint-only view
    complaint_stats_weekly = None  # used by combined view
    complaint_stats_monthly = None
    complaint_stats_quarterly = None

    if section == 'combined':
        # Fetch ALL three periods so the template can render each chart
        complaint_stats_weekly = _fetch_weekly()
        complaint_stats_monthly = _fetch_monthly()
        complaint_stats_quarterly = _fetch_quarterly()
    else:
        # Complaint-only: fetch just the selected period and also expose it
        # through the three named vars so the template is consistent
        if period == 'weekly':
            complaint_stats = _fetch_weekly()
            complaint_stats_weekly = complaint_stats
        elif period == 'quarterly':
            complaint_stats = _fetch_quarterly()
            complaint_stats_quarterly = complaint_stats
        else:
            complaint_stats = _fetch_monthly()
            complaint_stats_monthly = complaint_stats

    # ── Overall status counts ────────────────────────────────────────────────
    cur.execute("""
        SELECT
            COUNT(CASE WHEN status = 'Pending'     THEN 1 END) AS pending,
            COUNT(CASE WHEN status = 'In Progress' THEN 1 END) AS in_progress,
            COUNT(CASE WHEN status = 'Solved'      THEN 1 END) AS solved,
            COUNT(CASE WHEN status = 'Rejected'    THEN 1 END) AS rejected
        FROM complaints
    """)
    status_counts = cur.fetchone()

    # ── Student statistics ───────────────────────────────────────────────────
    cur.execute("SELECT COUNT(*) AS total_students FROM users WHERE role = 'student'")
    total_students = cur.fetchone()['total_students']

    cur.execute("""
        SELECT
            CASE
                WHEN year_level LIKE '%1%' OR year_level LIKE '%first%'   THEN '1st Year'
                WHEN year_level LIKE '%2%' OR year_level LIKE '%second%'  THEN '2nd Year'
                WHEN year_level LIKE '%3%' OR year_level LIKE '%third%'   THEN '3rd Year'
                WHEN year_level LIKE '%4%' OR year_level LIKE '%fourth%'  THEN '4th Year'
                ELSE year_level
            END AS normalized_year,
            COUNT(*) AS count
        FROM users
        WHERE role = 'student' AND year_level IS NOT NULL
        GROUP BY normalized_year
        ORDER BY
            CASE normalized_year
                WHEN '1st Year' THEN 1
                WHEN '2nd Year' THEN 2
                WHEN '3rd Year' THEN 3
                WHEN '4th Year' THEN 4
                ELSE 5
            END,
            count DESC
    """)
    year_levels = cur.fetchall()

    cur.execute("""
        SELECT course, COUNT(*) AS count
        FROM users
        WHERE role = 'student' AND course IS NOT NULL
        GROUP BY course
        ORDER BY count DESC
        LIMIT 20
    """)
    courses = cur.fetchall()

    cur.execute("""
        SELECT COUNT(DISTINCT course) AS total_courses
        FROM users
        WHERE role = 'student' AND course IS NOT NULL
    """)
    total_courses = cur.fetchone()['total_courses']

    student_stats = {
        'total_students': total_students,
        'year_levels': year_levels,
        'most_common_year_level': year_levels[0] if year_levels else None,
        'courses': courses,
        'most_represented_course': courses[0] if courses else None,
        'total_courses': total_courses,
    }

    cur.close()

    return render_template(
        'admin/admin_reports.html',
        complaint_types=complaint_types,
        complaint_stats=complaint_stats,
        complaint_stats_weekly=complaint_stats_weekly,
        complaint_stats_monthly=complaint_stats_monthly,
        complaint_stats_quarterly=complaint_stats_quarterly,
        period=period,
        section=section,
        pending_count=status_counts['pending'],
        inprogress_count=status_counts['in_progress'],
        solved_count=status_counts['solved'],
        rejected_count=status_counts['rejected'],
        student_stats=student_stats,
    )


@app.route('/admin/reports/export')
def admin_reports_export():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    export_format = request.args.get('format', 'pdf')
    section = request.args.get('section', 'complaint')
    period = request.args.get('period', 'monthly')

    cur = mysql.connection.cursor()

    if section == 'combined':
        # Get both complaint and student data for combined export
        # Get complaint data
        cur.execute("""
            SELECT c.id, c.description, c.status, c.created_at,
                   c.incident_date, c.incident_time, c.location,
                   cc.name as category, u.full_name as student_name, u.student_id
            FROM complaints c
            JOIN complaint_categories cc ON c.category_id = cc.id
            JOIN users u ON c.student_id = u.id
            ORDER BY c.created_at DESC
        """)
        complaints = cur.fetchall()

        # Get complaint stats
        cur.execute("""
            SELECT cc.name, COUNT(c.id) as count
            FROM complaint_categories cc
            LEFT JOIN complaints c ON cc.id = c.category_id
            GROUP BY cc.id, cc.name
            ORDER BY count DESC
        """)
        complaint_types = cur.fetchall()

        # Get complaint status counts
        cur.execute("""
            SELECT 
                COUNT(CASE WHEN status = 'Pending' THEN 1 END) as pending,
                COUNT(CASE WHEN status = 'In Progress' THEN 1 END) as in_progress,
                COUNT(CASE WHEN status = 'Solved' THEN 1 END) as solved,
                COUNT(CASE WHEN status = 'Rejected' THEN 1 END) as rejected
            FROM complaints
        """)
        status_counts = cur.fetchone()

        # Get student data
        cur.execute("""
            SELECT id, full_name, student_id, username, email, course, year_level, created_at
            FROM users
            WHERE role = 'student'
            ORDER BY created_at DESC
        """)
        students = cur.fetchall()

        # Get course distribution
        cur.execute("""
            SELECT course, COUNT(*) as count
            FROM users
            WHERE role = 'student' AND course IS NOT NULL
            GROUP BY course
            ORDER BY count DESC
        """)
        courses = cur.fetchall()

        # Get year level distribution
        cur.execute("""
            SELECT year_level, COUNT(*) as count
            FROM users
            WHERE role = 'student' AND year_level IS NOT NULL
            GROUP BY year_level
            ORDER BY count DESC
        """)
        year_levels = cur.fetchall()

        # Generate combined export based on format
        if export_format == 'word':
            try:
                from docx import Document
                from docx.shared import Inches
                from docx.enum.text import WD_ALIGN_PARAGRAPH
                from io import BytesIO

                # Debug: Check data availability
                print(f"DEBUG: Word export - complaints count: {len(complaints) if complaints else 0}")
                print(f"DEBUG: Word export - students count: {len(students) if students else 0}")
                print(f"DEBUG: Word export - complaint_types count: {len(complaint_types) if complaint_types else 0}")
                print(f"DEBUG: Word export - courses count: {len(courses) if courses else 0}")
                print(f"DEBUG: Word export - year_levels count: {len(year_levels) if year_levels else 0}")

                document = Document()

                # Title
                title = document.add_heading('Complaint and Student Reports', 0)
                title.alignment = WD_ALIGN_PARAGRAPH.CENTER

                # Complaint Reports Section
                document.add_heading('Complaint Reports', level=1)
                document.add_paragraph('Summary')
                total_complaints = len(complaints)
                p = document.add_paragraph(f'Total Complaints: {total_complaints}')
                p = document.add_paragraph(f'Pending: {status_counts["pending"]}')
                p = document.add_paragraph(f'In Progress: {status_counts["in_progress"]}')
                p = document.add_paragraph(f'Solved: {status_counts["solved"]}')

                # Category breakdown
                if complaint_types:
                    document.add_paragraph('Category Breakdown')
                    table = document.add_table(rows=len(complaint_types) + 1, cols=2)
                    table.style = 'Table Grid'

                    # Header row
                    hdr_cells = table.rows[0].cells
                    hdr_cells[0].text = 'Category'
                    hdr_cells[1].text = 'Count'

                    # Data rows
                    for i, cat in enumerate(complaint_types):
                        row_cells = table.rows[i + 1].cells
                        row_cells[0].text = cat['name']
                        row_cells[1].text = str(cat['count'])

                # Complaint details table
                if complaints:
                    document.add_paragraph('Complaint Details')
                    table = document.add_table(rows=len(complaints) + 1, cols=6)
                    table.style = 'Table Grid'

                    # Header row
                    hdr_cells = table.rows[0].cells
                    hdr_cells[0].text = 'ID'
                    hdr_cells[1].text = 'Description'
                    hdr_cells[2].text = 'Category'
                    hdr_cells[3].text = 'Student'
                    hdr_cells[4].text = 'Status'
                    hdr_cells[5].text = 'Created'

                    # Data rows
                    for i, complaint in enumerate(complaints):
                        row_cells = table.rows[i + 1].cells
                        row_cells[0].text = str(complaint['id'])
                        row_cells[1].text = complaint['description'][:50] + '...' if len(
                            complaint['description']) > 50 else complaint['description']
                        row_cells[2].text = complaint['category']
                        row_cells[3].text = complaint['student_name']
                        row_cells[4].text = complaint['status']
                        row_cells[5].text = complaint['created_at'].strftime('%Y-%m-%d') if complaint[
                            'created_at'] else ''

                # Student Reports Section
                document.add_heading('Student Reports', level=1)
                document.add_paragraph('Summary')
                p = document.add_paragraph(f'Total Students: {len(students)}')

                # Course distribution
                if courses:
                    document.add_paragraph('Course Distribution')
                    table = document.add_table(rows=len(courses) + 1, cols=2)
                    table.style = 'Table Grid'

                    # Header row
                    hdr_cells = table.rows[0].cells
                    hdr_cells[0].text = 'Course'
                    hdr_cells[1].text = 'Count'

                    # Data rows
                    for i, course in enumerate(courses):
                        row_cells = table.rows[i + 1].cells
                        row_cells[0].text = course['course']
                        row_cells[1].text = str(course['count'])

                # Year level distribution
                if year_levels:
                    document.add_paragraph('Year Level Distribution')
                    table = document.add_table(rows=len(year_levels) + 1, cols=2)
                    table.style = 'Table Grid'

                    # Header row
                    hdr_cells = table.rows[0].cells
                    hdr_cells[0].text = 'Year Level'
                    hdr_cells[1].text = 'Count'

                    # Data rows
                    for i, yl in enumerate(year_levels):
                        row_cells = table.rows[i + 1].cells
                        row_cells[0].text = yl['year_level']
                        row_cells[1].text = str(yl['count'])

                # Student details table
                if students:
                    document.add_paragraph('Student Details')
                    table = document.add_table(rows=len(students) + 1, cols=6)
                    table.style = 'Table Grid'

                    # Header row
                    hdr_cells = table.rows[0].cells
                    hdr_cells[0].text = 'ID'
                    hdr_cells[1].text = 'Name'
                    hdr_cells[2].text = 'Student ID'
                    hdr_cells[3].text = 'Course'
                    hdr_cells[4].text = 'Year Level'
                    hdr_cells[5].text = 'Joined'

                    # Data rows
                    for i, student in enumerate(students):
                        row_cells = table.rows[i + 1].cells
                        row_cells[0].text = str(student['id'])
                        row_cells[1].text = student['full_name']
                        row_cells[2].text = student['student_id'] or ''
                        row_cells[3].text = student['course'] or ''
                        row_cells[4].text = student['year_level'] or ''
                        row_cells[5].text = student['created_at'].strftime('%Y-%m-%d') if student['created_at'] else ''

                buffer = BytesIO()
                document.save(buffer)
                buffer.seek(0)

                response = make_response(buffer.getvalue())
                response.headers[
                    'Content-Type'] = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                response.headers['Content-Disposition'] = 'attachment; filename=Complaint_and_Student_Reports.docx'
                return response

            except ImportError:
                flash('Word export requires python-docx package. Please install it with: pip install python-docx',
                      'danger')
                return redirect(url_for('admin_reports'))
            except Exception as e:
                flash(f'Error generating Word export: {str(e)}', 'danger')
                return redirect(url_for('admin_reports'))

        elif export_format == 'pdf':
            try:
                from reportlab.lib import colors
                from reportlab.lib.pagesizes import letter, A4
                from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, PageBreak
                from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
                from reportlab.lib.units import inch
                from io import BytesIO

                buffer = BytesIO()
                doc = SimpleDocTemplate(buffer, pagesize=A4)
                styles = getSampleStyleSheet()
                story = []

                # Title
                title_style = ParagraphStyle(
                    'CustomTitle',
                    parent=styles['Heading1'],
                    fontSize=16,
                    spaceAfter=30,
                    alignment=1  # Center
                )
                story.append(Paragraph("Complaint and Student Reports", title_style))
                story.append(Spacer(1, 12))

                # Complaint Reports Section
                complaint_title_style = ParagraphStyle(
                    'ComplaintTitle',
                    parent=styles['Heading1'],
                    fontSize=14,
                    spaceAfter=20,
                    alignment=0  # Left
                )
                story.append(Paragraph("Complaint Reports", complaint_title_style))
                story.append(Spacer(1, 12))

                # Summary section
                summary_style = ParagraphStyle(
                    'Summary',
                    parent=styles['Normal'],
                    fontSize=12,
                    spaceAfter=20
                )
                total_complaints = len(complaints)
                story.append(Paragraph(f"Total Complaints: {total_complaints}", summary_style))
                story.append(Paragraph(f"Pending: {status_counts['pending']}", summary_style))
                story.append(Paragraph(f"In Progress: {status_counts['in_progress']}", summary_style))
                story.append(Paragraph(f"Solved: {status_counts['solved']}", summary_style))
                story.append(Spacer(1, 20))

                # Category breakdown
                if complaint_types:
                    story.append(Paragraph("Category Breakdown:", styles['Heading2']))
                    story.append(Spacer(1, 12))

                    category_data = [['Category', 'Count']]
                    for cat in complaint_types:
                        category_data.append([cat['name'], str(cat['count'])])

                    category_table = Table(category_data)
                    category_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('FONTSIZE', (0, 0), (-1, 0), 14),
                        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black)
                    ]))
                    story.append(category_table)
                    story.append(Spacer(1, 20))

                # Complaints table
                if complaints:
                    story.append(Paragraph("Complaint Details:", styles['Heading2']))
                    story.append(Spacer(1, 12))

                    complaint_data = [['ID', 'Description', 'Category', 'Student', 'Status', 'Created']]
                    for complaint in complaints[:50]:  # Limit to first 50 for PDF
                        created_date = complaint['created_at'].strftime('%Y-%m-%d') if complaint['created_at'] else ''
                        description_text = complaint['description'] or ''
                        complaint_data.append([
                            str(complaint['id']),
                            description_text[:30] + '...' if len(description_text) > 30 else description_text,
                            complaint['category'],
                            complaint['student_name'],
                            complaint['status'],
                            created_date
                        ])

                    complaint_table = Table(complaint_data,
                                            colWidths=[0.5 * inch, 2 * inch, 1.5 * inch, 1.5 * inch, 1 * inch,
                                                       1 * inch])
                    complaint_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('FONTSIZE', (0, 0), (-1, 0), 10),
                        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black),
                        ('FONTSIZE', (0, 1), (-1, -1), 8),
                        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')
                    ]))
                    story.append(complaint_table)
                    story.append(Spacer(1, 20))

                # Add page break before student reports
                story.append(PageBreak())

                # Student Reports Section
                story.append(Paragraph("Student Reports", complaint_title_style))
                story.append(Spacer(1, 12))

                # Summary
                story.append(Paragraph(f"Total Students: {len(students)}", summary_style))
                story.append(Spacer(1, 20))

                # Course distribution
                if courses:
                    story.append(Paragraph("Course Distribution:", styles['Heading2']))
                    story.append(Spacer(1, 12))

                    course_data = [['Course', 'Count']]
                    for course in courses:
                        course_data.append([course['course'], str(course['count'])])

                    course_table = Table(course_data)
                    course_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('FONTSIZE', (0, 0), (-1, 0), 14),
                        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black)
                    ]))
                    story.append(course_table)
                    story.append(Spacer(1, 20))

                # Year level distribution
                if year_levels:
                    story.append(Paragraph("Year Level Distribution:", styles['Heading2']))
                    story.append(Spacer(1, 12))

                    year_data = [['Year Level', 'Count']]
                    for yl in year_levels:
                        year_data.append([yl['year_level'], str(yl['count'])])

                    year_table = Table(year_data)
                    year_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('FONTSIZE', (0, 0), (-1, 0), 14),
                        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black)
                    ]))
                    story.append(year_table)
                    story.append(Spacer(1, 20))

                # Student details table
                if students:
                    story.append(Paragraph("Student Details:", styles['Heading2']))
                    story.append(Spacer(1, 12))

                    student_data = [['ID', 'Name', 'Student ID', 'Course', 'Year Level', 'Joined']]
                    for student in students[:100]:  # Limit for PDF
                        joined_date = student['created_at'].strftime('%Y-%m-%d') if student['created_at'] else ''
                        student_data.append([
                            str(student['id']),
                            student['full_name'],
                            student['student_id'] or '',
                            student['course'] or '',
                            student['year_level'] or '',
                            joined_date
                        ])

                    student_table = Table(student_data,
                                          colWidths=[0.5 * inch, 1.5 * inch, 1 * inch, 1.5 * inch, 1 * inch, 1 * inch])
                    student_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('FONTSIZE', (0, 0), (-1, 0), 10),
                        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black),
                        ('FONTSIZE', (0, 1), (-1, -1), 8),
                        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')
                    ]))
                    story.append(student_table)

                doc.build(story)
                buffer.seek(0)

                response = make_response(buffer.getvalue())
                response.headers['Content-Type'] = 'application/pdf'
                response.headers['Content-Disposition'] = 'attachment; filename=Complaint_and_Student_Reports.pdf'
                return response

            except ImportError:
                flash('PDF export requires reportlab package. Please install it with: pip install reportlab', 'danger')
                return redirect(url_for('admin_reports'))
            except Exception as e:
                flash(f'Error generating PDF export: {str(e)}', 'danger')
                return redirect(url_for('admin_reports'))

        elif export_format == 'excel':
            try:
                from io import BytesIO

                buffer = BytesIO()
                with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                    # Complaint Summary Sheet
                    summary_data = [
                        ['Metric', 'Count'],
                        ['Total Complaints', len(complaints)],
                        ['Pending', status_counts['pending']],
                        ['In Progress', status_counts['in_progress']],
                        ['Solved', status_counts['solved']],
                        ['Total Students', len(students)]
                    ]
                    summary_df = pd.DataFrame(summary_data[1:], columns=summary_data[0])
                    summary_df.to_excel(writer, sheet_name='Summary', index=False)

                    # Complaint Details Sheet
                    if complaints:
                        complaint_df = pd.DataFrame(complaints)

                        # Format datetime columns
                        if 'created_at' in complaint_df.columns:
                            complaint_df['created_at'] = pd.to_datetime(complaint_df['created_at']).dt.strftime(
                                '%Y-%m-%d %H:%M:%S')
                        if 'updated_at' in complaint_df.columns:
                            complaint_df['updated_at'] = pd.to_datetime(complaint_df['updated_at']).dt.strftime(
                                '%Y-%m-%d %H:%M:%S')
                        if 'incident_date' in complaint_df.columns:
                            complaint_df['incident_date'] = pd.to_datetime(complaint_df['incident_date']).dt.strftime(
                                '%Y-%m-%d')

                        # Handle NaN values
                        complaint_df = complaint_df.fillna('')
                        complaint_df.to_excel(writer, sheet_name='Complaint Details', index=False)

                    # Complaint Categories Sheet
                    if complaint_types:
                        cat_df = pd.DataFrame(complaint_types)
                        cat_df = cat_df.fillna('')
                        cat_df.to_excel(writer, sheet_name='Complaint Categories', index=False)

                    # Student Details Sheet
                    if students:
                        student_df = pd.DataFrame(students)

                        # Format datetime columns
                        if 'created_at' in student_df.columns:
                            student_df['created_at'] = pd.to_datetime(student_df['created_at']).dt.strftime(
                                '%Y-%m-%d %H:%M:%S')

                        # Handle NaN values
                        student_df = student_df.fillna('')
                        student_df.to_excel(writer, sheet_name='Student Details', index=False)

                    # Course Distribution Sheet
                    if courses:
                        course_df = pd.DataFrame(courses)
                        course_df = course_df.fillna('')
                        course_df.to_excel(writer, sheet_name='Course Distribution', index=False)

                    # Year Level Distribution Sheet
                    if year_levels:
                        year_df = pd.DataFrame(year_levels)
                        year_df = year_df.fillna('')
                        year_df.to_excel(writer, sheet_name='Year Level Distribution', index=False)

                buffer.seek(0)
                response = make_response(buffer.getvalue())
                response.headers['Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                response.headers['Content-Disposition'] = 'attachment; filename=Complaint_and_Student_Reports.xlsx'
                return response

            except ImportError:
                flash(
                    'Excel export requires pandas and openpyxl packages. Please install them with: pip install pandas openpyxl',
                    'danger')
                return redirect(url_for('admin_reports'))
            except Exception as e:
                flash(f'Error generating Excel export: {str(e)}', 'danger')
                return redirect(url_for('admin_reports'))

    elif section == 'complaint':
        # Get complaint data for export
        cur.execute("""
            SELECT c.id, c.description, c.status, c.created_at,
                   c.incident_date, c.incident_time, c.location,
                   cc.name as category, u.full_name as student_name, u.student_id
            FROM complaints c
            JOIN complaint_categories cc ON c.category_id = cc.id
            JOIN users u ON c.student_id = u.id
            ORDER BY c.created_at DESC
        """)
        complaints = cur.fetchall()

        # Get complaint stats
        cur.execute("""
            SELECT cc.name, COUNT(c.id) as count
            FROM complaint_categories cc
            LEFT JOIN complaints c ON cc.id = c.category_id
            GROUP BY cc.id, cc.name
            ORDER BY count DESC
        """)
        complaint_types = cur.fetchall()

        # Get status counts
        cur.execute("""
            SELECT
                COUNT(CASE WHEN status = 'Pending' THEN 1 END) as pending,
                COUNT(CASE WHEN status = 'In Progress' THEN 1 END) as in_progress,
                COUNT(CASE WHEN status = 'Solved' THEN 1 END) as solved,
                COUNT(CASE WHEN status = 'Rejected' THEN 1 END) as rejected
            FROM complaints
        """)
        status_counts = cur.fetchone()

        if export_format == 'word':
            try:
                from docx import Document
                from docx.shared import Inches
                from docx.enum.text import WD_ALIGN_PARAGRAPH
                from io import BytesIO

                document = Document()

                # Title
                title = document.add_heading('Complaint Reports Export', 0)
                title.alignment = WD_ALIGN_PARAGRAPH.CENTER

                # Summary section
                document.add_heading('Summary', level=1)
                total_complaints = len(complaints)
                p = document.add_paragraph(f'Total Complaints: {total_complaints}')
                p = document.add_paragraph(f'Pending: {status_counts["pending"]}')
                p = document.add_paragraph(f'In Progress: {status_counts["in_progress"]}')
                p = document.add_paragraph(f'Solved: {status_counts["solved"]}')

                # Category breakdown
                if complaint_types:
                    document.add_heading('Category Breakdown', level=1)
                    table = document.add_table(rows=len(complaint_types) + 1, cols=2)
                    table.style = 'Table Grid'

                    # Header row
                    hdr_cells = table.rows[0].cells
                    hdr_cells[0].text = 'Category'
                    hdr_cells[1].text = 'Count'

                    # Data rows
                    for i, cat in enumerate(complaint_types):
                        row_cells = table.rows[i + 1].cells
                        row_cells[0].text = cat['name'] or ''
                        row_cells[1].text = str(cat['count'])

                # Recent complaints
                if complaints:
                    document.add_heading('Recent Complaint Details', level=1)
                    table = document.add_table(rows=min(len(complaints), 50) + 1, cols=6)
                    table.style = 'Table Grid'

                    # Header row
                    hdr_cells = table.rows[0].cells
                    hdr_cells[0].text = 'ID'
                    hdr_cells[1].text = 'Description'
                    hdr_cells[2].text = 'Category'
                    hdr_cells[3].text = 'Student'
                    hdr_cells[4].text = 'Status'
                    hdr_cells[5].text = 'Created'

                    # Data rows
                    for i, complaint in enumerate(complaints[:50]):  # Limit to first 50
                        row_cells = table.rows[i + 1].cells
                        row_cells[0].text = str(complaint['id'])
                        description_text = complaint['description'] or ''
                        row_cells[1].text = description_text[:50] + '...' if len(
                            description_text) > 50 else description_text
                        row_cells[2].text = complaint['category'] or ''
                        row_cells[3].text = complaint['student_name'] or ''
                        row_cells[4].text = complaint['status'] or ''
                        created_date = complaint['created_at'].strftime('%Y-%m-%d') if complaint['created_at'] else ''
                        row_cells[5].text = created_date

                buffer = BytesIO()
                document.save(buffer)
                buffer.seek(0)

                response = make_response(buffer.getvalue())
                response.headers[
                    'Content-Type'] = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                response.headers['Content-Disposition'] = 'attachment; filename=complaint_reports.docx'
                return response

            except ImportError:
                flash('Word export requires python-docx package. Please install it with: pip install python-docx',
                      'danger')
                return redirect(url_for('admin_reports'))
            except Exception as e:
                flash(f'Error generating Word export: {str(e)}', 'danger')
                return redirect(url_for('admin_reports'))

        elif export_format == 'pdf':
            try:
                from reportlab.lib import colors
                from reportlab.lib.pagesizes import letter, A4
                from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
                from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
                from reportlab.lib.units import inch
                from io import BytesIO

                buffer = BytesIO()
                doc = SimpleDocTemplate(buffer, pagesize=A4)
                styles = getSampleStyleSheet()
                story = []

                # Title
                title_style = ParagraphStyle(
                    'CustomTitle',
                    parent=styles['Heading1'],
                    fontSize=16,
                    spaceAfter=30,
                    alignment=1  # Center
                )
                story.append(Paragraph("Complaint Reports Export", title_style))
                story.append(Spacer(1, 12))

                # Summary section
                summary_style = ParagraphStyle(
                    'Summary',
                    parent=styles['Normal'],
                    fontSize=12,
                    spaceAfter=20
                )
                total_complaints = len(complaints)
                story.append(Paragraph(f"Total Complaints: {total_complaints}", summary_style))
                story.append(Paragraph(f"Pending: {status_counts['pending']}", summary_style))
                story.append(Paragraph(f"In Progress: {status_counts['in_progress']}", summary_style))
                story.append(Paragraph(f"Solved: {status_counts['solved']}", summary_style))
                story.append(Spacer(1, 20))

                # Category breakdown
                if complaint_types:
                    story.append(Paragraph("Category Breakdown:", styles['Heading2']))
                    story.append(Spacer(1, 12))

                category_data = [['Category', 'Count']]
                for cat in complaint_types:
                    category_data.append([cat['name'], str(cat['count'])])

                category_table = Table(category_data)
                category_table.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, 0), 14),
                    ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                    ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                    ('GRID', (0, 0), (-1, -1), 1, colors.black)
                ]))
                story.append(category_table)
                story.append(Spacer(1, 20))

                # Complaints table
                if complaints:
                    story.append(Paragraph("Complaint Details:", styles['Heading2']))
                    story.append(Spacer(1, 12))

                    complaint_data = [['ID', 'Description', 'Category', 'Student', 'Status', 'Created']]
                    for complaint in complaints[:50]:  # Limit to first 50 for PDF
                        created_date = complaint['created_at'].strftime('%Y-%m-%d') if complaint['created_at'] else ''
                        description_text = complaint['description'] or ''
                        complaint_data.append([
                            str(complaint['id']),
                            description_text[:30] + '...' if len(description_text) > 30 else description_text,
                            complaint['category'],
                            complaint['student_name'],
                            complaint['status'],
                            created_date
                        ])

                    complaint_table = Table(complaint_data,
                                            colWidths=[0.5 * inch, 2 * inch, 1.5 * inch, 1.5 * inch, 1 * inch,
                                                       1 * inch])
                    complaint_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('FONTSIZE', (0, 0), (-1, 0), 10),
                        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black),
                        ('FONTSIZE', (0, 1), (-1, -1), 8),
                        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')
                    ]))
                    story.append(complaint_table)

                doc.build(story)
                buffer.seek(0)

                response = make_response(buffer.getvalue())
                response.headers['Content-Type'] = 'application/pdf'
                response.headers['Content-Disposition'] = 'attachment; filename=complaint_reports.pdf'
                return response

            except ImportError:
                flash('PDF export requires reportlab package. Please install it with: pip install reportlab', 'danger')
                return redirect(url_for('admin_reports'))
            except Exception as e:
                flash(f'Error generating PDF export: {str(e)}', 'danger')
                return redirect(url_for('admin_reports'))

        elif export_format == 'excel':
            try:
                from io import BytesIO

                if complaints:
                    # Convert to DataFrame with proper formatting
                    df = pd.DataFrame(complaints)

                    # Format datetime columns
                    if 'created_at' in df.columns:
                        df['created_at'] = pd.to_datetime(df['created_at']).dt.strftime('%Y-%m-%d %H:%M:%S')
                    if 'updated_at' in df.columns:
                        df['updated_at'] = pd.to_datetime(df['updated_at']).dt.strftime('%Y-%m-%d %H:%M:%S')
                    if 'incident_date' in df.columns:
                        df['incident_date'] = pd.to_datetime(df['incident_date']).dt.strftime('%Y-%m-%d')

                    # Handle NaN values
                    df = df.fillna('')

                    buffer = BytesIO()
                    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                        # Main complaints sheet
                        df.to_excel(writer, sheet_name='Complaints', index=False)

                        # Category summary sheet
                        if complaint_types:
                            cat_df = pd.DataFrame(complaint_types)
                            cat_df = cat_df.fillna('')
                            cat_df.to_excel(writer, sheet_name='Categories', index=False)

                        # Status summary sheet
                        status_data = [
                            ['Status', 'Count'],
                            ['Pending', status_counts['pending']],
                            ['In Progress', status_counts['in_progress']],
                            ['Solved', status_counts['solved']]
                        ]
                        status_df = pd.DataFrame(status_data[1:], columns=status_data[0])
                        status_df.to_excel(writer, sheet_name='Status Summary', index=False)

                    buffer.seek(0)
                    response = make_response(buffer.getvalue())
                    response.headers[
                        'Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                    response.headers['Content-Disposition'] = 'attachment; filename=complaint_reports.xlsx'
                    return response
                else:
                    # Return empty Excel file if no data
                    buffer = BytesIO()
                    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                        empty_df = pd.DataFrame(columns=['ID', 'Description', 'Status', 'Created'])
                        empty_df.to_excel(writer, sheet_name='Complaints', index=False)

                    buffer.seek(0)
                    response = make_response(buffer.getvalue())
                    response.headers[
                        'Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                    response.headers['Content-Disposition'] = 'attachment; filename=complaint_reports_empty.xlsx'
                    return response

            except ImportError:
                flash(
                    'Excel export requires pandas and openpyxl packages. Please install them with: pip install pandas openpyxl',
                    'danger')
                return redirect(url_for('admin_reports'))
            except Exception as e:
                flash(f'Error generating Excel export: {str(e)}', 'danger')
                return redirect(url_for('admin_reports'))

    elif section == 'student':
        # Get student data for export
        cur.execute("""
            SELECT id, full_name, student_id, username, email, course, year_level, created_at
            FROM users
            WHERE role = 'student'
            ORDER BY created_at DESC
        """)
        students = cur.fetchall()

        # Get course distribution
        cur.execute("""
            SELECT course, COUNT(*) as count
            FROM users
            WHERE role = 'student' AND course IS NOT NULL
            GROUP BY course
            ORDER BY count DESC
        """)
        courses = cur.fetchall()

        # Get year level distribution
        cur.execute("""
            SELECT year_level, COUNT(*) as count
            FROM users
            WHERE role = 'student' AND year_level IS NOT NULL
            GROUP BY year_level
            ORDER BY count DESC
        """)
        year_levels = cur.fetchall()

        if export_format == 'word':
            try:
                from docx import Document
                from docx.shared import Inches
                from docx.enum.text import WD_ALIGN_PARAGRAPH
                from io import BytesIO

                document = Document()

                # Title
                title = document.add_heading('Student Reports Export', 0)
                title.alignment = WD_ALIGN_PARAGRAPH.CENTER

                # Summary section
                document.add_heading('Summary', level=1)
                p = document.add_paragraph(f'Total Students: {len(students)}')

                # Course distribution
                if courses:
                    document.add_heading('Course Distribution', level=1)
                    table = document.add_table(rows=len(courses) + 1, cols=2)
                    table.style = 'Table Grid'

                    # Header row
                    hdr_cells = table.rows[0].cells
                    hdr_cells[0].text = 'Course'
                    hdr_cells[1].text = 'Count'

                    # Data rows
                    for i, course in enumerate(courses):
                        row_cells = table.rows[i + 1].cells
                        row_cells[0].text = course['course'] or ''
                        row_cells[1].text = str(course['count'])

                # Year level distribution
                if year_levels:
                    document.add_heading('Year Level Distribution', level=1)
                    table = document.add_table(rows=len(year_levels) + 1, cols=2)
                    table.style = 'Table Grid'

                    # Header row
                    hdr_cells = table.rows[0].cells
                    hdr_cells[0].text = 'Year Level'
                    hdr_cells[1].text = 'Count'

                    # Data rows
                    for i, yl in enumerate(year_levels):
                        row_cells = table.rows[i + 1].cells
                        row_cells[0].text = yl['year_level'] or ''
                        row_cells[1].text = str(yl['count'])

                # Student details
                if students:
                    document.add_heading('Student Details', level=1)
                    table = document.add_table(rows=min(len(students), 100) + 1, cols=6)
                    table.style = 'Table Grid'

                    # Header row
                    hdr_cells = table.rows[0].cells
                    hdr_cells[0].text = 'ID'
                    hdr_cells[1].text = 'Name'
                    hdr_cells[2].text = 'Student ID'
                    hdr_cells[3].text = 'Course'
                    hdr_cells[4].text = 'Year Level'
                    hdr_cells[5].text = 'Joined'

                    # Data rows
                    for i, student in enumerate(students[:100]):  # Limit for Word
                        row_cells = table.rows[i + 1].cells
                        row_cells[0].text = str(student['id'])
                        row_cells[1].text = student['full_name'] or ''
                        row_cells[2].text = student['student_id'] or ''
                        row_cells[3].text = student['course'] or ''
                        row_cells[4].text = student['year_level'] or ''
                        joined_date = student['created_at'].strftime('%Y-%m-%d') if student['created_at'] else ''
                        row_cells[5].text = joined_date

                buffer = BytesIO()
                document.save(buffer)
                buffer.seek(0)

                response = make_response(buffer.getvalue())
                response.headers[
                    'Content-Type'] = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
                response.headers['Content-Disposition'] = 'attachment; filename=student_reports.docx'
                return response

            except ImportError:
                flash('Word export requires python-docx package. Please install it with: pip install python-docx',
                      'danger')
                return redirect(url_for('admin_reports'))
            except Exception as e:
                flash(f'Error generating Word export: {str(e)}', 'danger')
                return redirect(url_for('admin_reports'))

        elif export_format == 'pdf':
            try:
                from reportlab.lib import colors
                from reportlab.lib.pagesizes import letter, A4
                from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
                from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
                from reportlab.lib.units import inch
                from io import BytesIO

                buffer = BytesIO()
                doc = SimpleDocTemplate(buffer, pagesize=A4)
                styles = getSampleStyleSheet()
                story = []

                # Title
                title_style = ParagraphStyle(
                    'CustomTitle',
                    parent=styles['Heading1'],
                    fontSize=16,
                    spaceAfter=30,
                    alignment=1
                )
                story.append(Paragraph("Student Reports Export", title_style))
                story.append(Spacer(1, 12))

                # Summary
                summary_style = ParagraphStyle(
                    'Summary',
                    parent=styles['Normal'],
                    fontSize=12,
                    spaceAfter=20
                )
                story.append(Paragraph(f"Total Students: {len(students)}", summary_style))
                story.append(Spacer(1, 20))

                # Course distribution
                if courses:
                    story.append(Paragraph("Course Distribution:", styles['Heading2']))
                    story.append(Spacer(1, 12))

                    course_data = [['Course', 'Count']]
                    for course in courses:
                        course_data.append([course['course'], str(course['count'])])

                    course_table = Table(course_data)
                    course_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('FONTSIZE', (0, 0), (-1, 0), 14),
                        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black)
                    ]))
                    story.append(course_table)
                    story.append(Spacer(1, 20))

                # Year level distribution
                if year_levels:
                    story.append(Paragraph("Year Level Distribution:", styles['Heading2']))
                    story.append(Spacer(1, 12))

                    year_data = [['Year Level', 'Count']]
                    for yl in year_levels:
                        year_data.append([yl['year_level'], str(yl['count'])])

                    year_table = Table(year_data)
                    year_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('FONTSIZE', (0, 0), (-1, 0), 14),
                        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black)
                    ]))
                    story.append(year_table)
                    story.append(Spacer(1, 20))

                # Student details table
                if students:
                    story.append(Paragraph("Student Details:", styles['Heading2']))
                    story.append(Spacer(1, 12))

                    student_data = [['ID', 'Name', 'Student ID', 'Course', 'Year Level', 'Joined']]
                    for student in students[:100]:  # Limit for PDF
                        joined_date = student['created_at'].strftime('%Y-%m-%d') if student['created_at'] else ''
                        student_data.append([
                            str(student['id']),
                            student['full_name'],
                            student['student_id'] or '',
                            student['course'] or '',
                            student['year_level'] or '',
                            joined_date
                        ])

                    student_table = Table(student_data,
                                          colWidths=[0.5 * inch, 1.5 * inch, 1 * inch, 1.5 * inch, 1 * inch, 1 * inch])
                    student_table.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('FONTSIZE', (0, 0), (-1, 0), 10),
                        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
                        ('BACKGROUND', (0, 1), (-1, -1), colors.beige),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black),
                        ('FONTSIZE', (0, 1), (-1, -1), 8),
                        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE')
                    ]))
                    story.append(student_table)

                doc.build(story)
                buffer.seek(0)

                response = make_response(buffer.getvalue())
                response.headers['Content-Type'] = 'application/pdf'
                response.headers['Content-Disposition'] = 'attachment; filename=student_reports.pdf'
                return response

            except ImportError:
                flash('PDF export requires reportlab package. Please install it with: pip install reportlab', 'danger')
                return redirect(url_for('admin_reports'))
            except Exception as e:
                flash(f'Error generating PDF export: {str(e)}', 'danger')
                return redirect(url_for('admin_reports'))

        elif export_format == 'excel':
            try:
                from io import BytesIO

                if students:
                    # Convert to DataFrame with proper formatting
                    df = pd.DataFrame(students)

                    # Format datetime columns
                    if 'created_at' in df.columns:
                        df['created_at'] = pd.to_datetime(df['created_at']).dt.strftime('%Y-%m-%d %H:%M:%S')

                    # Handle NaN values
                    df = df.fillna('')

                    buffer = BytesIO()
                    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                        # Main students sheet
                        df.to_excel(writer, sheet_name='Students', index=False)

                        # Course distribution sheet
                        if courses:
                            course_df = pd.DataFrame(courses)
                            course_df = course_df.fillna('')
                            course_df.to_excel(writer, sheet_name='Courses', index=False)

                        # Year level distribution sheet
                        if year_levels:
                            year_df = pd.DataFrame(year_levels)
                            year_df = year_df.fillna('')
                            year_df.to_excel(writer, sheet_name='Year Levels', index=False)

                    buffer.seek(0)
                    response = make_response(buffer.getvalue())
                    response.headers[
                        'Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                    response.headers['Content-Disposition'] = 'attachment; filename=student_reports.xlsx'
                    return response
                else:
                    # Return empty Excel file if no data
                    buffer = BytesIO()
                    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                        empty_df = pd.DataFrame(columns=['ID', 'Name', 'Student ID', 'Course', 'Year Level'])
                        empty_df.to_excel(writer, sheet_name='Students', index=False)

                    buffer.seek(0)
                    response = make_response(buffer.getvalue())
                    response.headers[
                        'Content-Type'] = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                    response.headers['Content-Disposition'] = 'attachment; filename=student_reports_empty.xlsx'
                    return response

            except ImportError:
                flash(
                    'Excel export requires pandas and openpyxl packages. Please install them with: pip install pandas openpyxl',
                    'danger')
                return redirect(url_for('admin_reports'))
            except Exception as e:
                flash(f'Error generating Excel export: {str(e)}', 'danger')
                return redirect(url_for('admin_reports'))

    cur.close()
    return redirect(url_for('admin_reports'))


# ──────────────────────────────────────────────────────────────────
# Academic Calendar admin routes (Phase 1)
# ──────────────────────────────────────────────────────────────────

@app.route('/admin/academic-calendar/add', methods=['POST'])
def admin_academic_calendar_add():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_academic_calendar_table()

    academic_year = (request.form.get('academic_year') or '').strip()
    semester = (request.form.get('semester') or '').strip()
    semester_start = (request.form.get('semester_start') or '').strip()
    semester_end = (request.form.get('semester_end') or '').strip()
    update_window_start = (request.form.get('update_window_start') or '').strip() or None
    update_window_end = (request.form.get('update_window_end') or '').strip() or None
    make_active = request.form.get('make_active') == 'on'

    if not academic_year or not semester or not semester_start or not semester_end:
        flash('Academic year, semester, and semester start/end dates are required.', 'danger')
        return redirect(url_for('admin_settings'))

    cur = mysql.connection.cursor()
    try:
        if make_active:
            cur.execute("UPDATE academic_calendar SET is_active = 0")

        cur.execute("""
            INSERT INTO academic_calendar
                (academic_year, semester, semester_start, semester_end,
                 update_window_start, update_window_end, is_active, created_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            academic_year, semester, semester_start, semester_end,
            update_window_start, update_window_end,
            1 if make_active else 0, session.get('user_id')
        ))
        mysql.connection.commit()
        flash(f'Academic period "{academic_year} - {semester}" created successfully.', 'success')
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('Failed to add academic calendar entry')
        flash('Could not create academic period. Please check the dates and try again.', 'danger')
    finally:
        cur.close()

    return redirect(url_for('admin_settings'))


@app.route('/admin/academic-calendar/<int:period_id>/edit', methods=['POST'])
def admin_academic_calendar_edit(period_id):
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_academic_calendar_table()

    academic_year = (request.form.get('academic_year') or '').strip()
    semester = (request.form.get('semester') or '').strip()
    semester_start = (request.form.get('semester_start') or '').strip()
    semester_end = (request.form.get('semester_end') or '').strip()
    update_window_start = (request.form.get('update_window_start') or '').strip() or None
    update_window_end = (request.form.get('update_window_end') or '').strip() or None

    if not academic_year or not semester or not semester_start or not semester_end:
        flash('Academic year, semester, and semester start/end dates are required.', 'danger')
        return redirect(url_for('admin_settings'))

    cur = mysql.connection.cursor()
    try:
        cur.execute("""
            UPDATE academic_calendar
            SET academic_year = %s, semester = %s, semester_start = %s, semester_end = %s,
                update_window_start = %s, update_window_end = %s
            WHERE id = %s
        """, (
            academic_year, semester, semester_start, semester_end,
            update_window_start, update_window_end, period_id
        ))
        mysql.connection.commit()
        flash('Academic period updated successfully.', 'success')
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('Failed to edit academic calendar entry')
        flash('Could not update academic period.', 'danger')
    finally:
        cur.close()

    return redirect(url_for('admin_settings'))


@app.route('/admin/academic-calendar/<int:period_id>/activate', methods=['POST'])
def admin_academic_calendar_activate(period_id):
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_academic_calendar_table()
    ensure_academic_period_tracking_column()

    cur = mysql.connection.cursor()
    try:
        cur.execute("SELECT id FROM academic_calendar WHERE id = %s", (period_id,))
        if not cur.fetchone():
            flash('Academic period not found.', 'danger')
            return redirect(url_for('admin_settings'))

        cur.execute("UPDATE academic_calendar SET is_active = 0")
        cur.execute("UPDATE academic_calendar SET is_active = 1 WHERE id = %s", (period_id,))
        mysql.connection.commit()
        flash('Active academic term updated. Students will be prompted to confirm their info on next login.', 'success')
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('Failed to activate academic calendar entry')
        flash('Could not set this academic period as active.', 'danger')
    finally:
        cur.close()

    return redirect(url_for('admin_settings'))


@app.route('/admin/academic-calendar/<int:period_id>/archive', methods=['POST'])
def admin_academic_calendar_archive(period_id):
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_academic_calendar_table()

    cur = mysql.connection.cursor()
    try:
        cur.execute("UPDATE academic_calendar SET is_active = 0 WHERE id = %s", (period_id,))
        mysql.connection.commit()
        flash('Academic period archived (no longer active).', 'info')
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('Failed to archive academic calendar entry')
        flash('Could not archive this academic period.', 'danger')
    finally:
        cur.close()

    return redirect(url_for('admin_settings'))


@app.route('/admin/academic-calendar/<int:period_id>/toggle-notifications', methods=['POST'])
def admin_academic_calendar_toggle_notifications(period_id):
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_academic_calendar_table()

    cur = mysql.connection.cursor()
    try:
        cur.execute("SELECT notifications_enabled FROM academic_calendar WHERE id = %s", (period_id,))
        row = cur.fetchone()
        if not row:
            flash('Academic period not found.', 'danger')
            return redirect(url_for('admin_settings'))

        new_val = 0 if row['notifications_enabled'] else 1
        cur.execute("UPDATE academic_calendar SET notifications_enabled = %s WHERE id = %s", (new_val, period_id))
        mysql.connection.commit()
        if new_val:
            flash('Update notifications re-enabled for this period.', 'success')
        else:
            flash('Update notifications temporarily disabled for this period.', 'warning')
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('Failed to toggle academic calendar notifications')
        flash('Could not update notification settings.', 'danger')
    finally:
        cur.close()

    return redirect(url_for('admin_settings'))


@app.route('/admin/academic-calendar/<int:period_id>/notify-now', methods=['POST'])
def admin_academic_calendar_notify_now(period_id):
    """Manually trigger the 'please update your info' prompt for all
    students by clearing their last_confirmed_period_id, so the
    student dashboard will show the prompt again on next visit."""
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_academic_calendar_table()
    ensure_academic_period_tracking_column()

    cur = mysql.connection.cursor()
    try:
        cur.execute("SELECT id FROM academic_calendar WHERE id = %s", (period_id,))
        if not cur.fetchone():
            flash('Academic period not found.', 'danger')
            return redirect(url_for('admin_settings'))

        cur.execute("""
            UPDATE users
            SET last_confirmed_period_id = NULL
            WHERE role = 'student'
              AND (last_confirmed_period_id IS NULL OR last_confirmed_period_id != %s)
        """, (period_id,))
        mysql.connection.commit()
        flash('Students will see the "confirm your info" prompt on their next login.', 'success')
    except Exception:
        mysql.connection.rollback()
        app.logger.exception('Failed to trigger manual update notification')
        flash('Could not trigger update notifications.', 'danger')
    finally:
        cur.close()

    return redirect(url_for('admin_settings'))


# Add admin settings route (placeholder)
@app.route('/admin/settings')
def admin_settings():
    if not is_logged_in() or not is_admin():
        return redirect(url_for('admin_login'))

    ensure_academic_calendar_table()
    ensure_student_academic_history_table()
    ensure_complaint_snapshot_columns()
    ensure_academic_period_tracking_column()

    cur = mysql.connection.cursor()

    # Get statistics for system information
    cur.execute("SELECT COUNT(*) as total FROM users WHERE role = 'student'")
    total_students = cur.fetchone()['total']

    cur.execute("SELECT COUNT(*) as total FROM complaints")
    total_complaints = cur.fetchone()['total']

    # Academic calendar entries, most recent first
    cur.execute("SELECT * FROM academic_calendar ORDER BY semester_start DESC, id DESC")
    academic_periods = cur.fetchall()

    cur.close()

    active_period = next((p for p in academic_periods if p['is_active']), None)

    return render_template('admin/admin_settings.html',
                           total_students=total_students,
                           total_complaints=total_complaints,
                           academic_periods=academic_periods,
                           active_period=active_period)


@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out', 'info')
    return redirect(url_for('index'))


if __name__ == '__main__':
    # Clear template cache
    app.jinja_env.cache = {}

    # Create upload folder
    if not os.path.exists(app.config['UPLOAD_FOLDER']):
        os.makedirs(app.config['UPLOAD_FOLDER'])

    # Ensure DB supports all complaint statuses used by the UI.
    with app.app_context():
        ensure_rejected_status_in_complaints()
        ensure_message_attachment_columns()
        ensure_user_profile_photo_column()
        ensure_announcements_and_notifications()
        ensure_academic_calendar_table()
        ensure_student_academic_history_table()
        ensure_complaint_snapshot_columns()
        ensure_academic_period_tracking_column()
        try:
            migrate_student_full_names_to_uppercase()
        except Exception:
            app.logger.exception('Startup student name migration skipped')

    # Print network information for debugging
    import socket
    import subprocess
    import platform


    def get_local_ip():
        """Get local IP address with fallback methods"""
        try:
            # Method 1: Connect to external service
            import urllib.request
            with urllib.request.urlopen('https://api.ipify.org?format=json', timeout=5) as response:
                data = response.read().decode()
                return json.loads(data)['ip']
        except:
            try:
                # Method 2: Use socket with external host
                s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                s.connect(("8.8.8.8", 80))
                return s.getsockname()[0]
            except:
                try:
                    # Method 3: Get local network IP
                    hostname = socket.gethostname()
                    local_ip = socket.gethostbyname(hostname)
                    # Check if it's a valid local IP
                    if local_ip.startswith(('192.168.', '10.', '172.')):
                        return local_ip
                    return "127.0.0.1"  # Fallback
                except:
                    return "127.0.0.1"  # Final fallback


    def get_all_network_ips():
        """Get all available network interfaces and IPs"""
        try:
            if platform.system() == "Windows":
                result = subprocess.run(['ipconfig'], capture_output=True, text=True)
                ips = []
                for line in result.stdout.split('\n'):
                    if 'IPv4 Address' in line:
                        ip = line.split(':')[-1].strip()
                        if ip and not ip.startswith('127.'):
                            ips.append(ip)
                return list(set(ips)) if ips else ["127.0.0.1"]
            else:
                # Linux/Mac
                result = subprocess.run(['ifconfig', 'ip', 'addr'], capture_output=True, text=True)
                ips = []
                for line in result.stdout.split('\n'):
                    if 'inet ' in line and '127.0.0.1' not in line:
                        parts = line.split()
                        for part in parts:
                            if '.' in part and len(part.split('.')) == 4:
                                ip = part.split(':')[0]
                                ips.append(ip)
                return list(set(ips)) if ips else ["127.0.0.1"]
        except:
            return ["127.0.0.1"]


    hostname = socket.gethostname()
    primary_ip = get_local_ip()
    all_ips = get_all_network_ips()

    # Try different host configurations
    hosts_to_try = ['0.0.0.0', '127.0.0.1', primary_ip]

    for host in hosts_to_try:
        try:
            print(f"\nTrying to start server on {host}:5001...")
            app.run(debug=True, host=host, port=5001)
            break
        except Exception as e:
            print(f"Failed on {host}: {e}")
            continue