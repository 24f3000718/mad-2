"""
tasks.py  —  All Celery background jobs for PlacePro

Tasks:
  1. export_applications_csv  — triggered by student, emails CSV
  2. send_deadline_reminders  — scheduled daily, emails students with upcoming deadlines
  3. send_monthly_report      — scheduled monthly, emails admin HTML report
"""

from celery_app import celery
import sqlite3
import csv
import io
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from datetime import date, timedelta


# ── Email config — fill these in with your Gmail credentials ──────────────────
EMAIL_HOST     = 'smtp.gmail.com'
EMAIL_PORT     = 587
EMAIL_USER     = os.environ.get('PP_EMAIL', 'your_email@gmail.com')
EMAIL_PASSWORD = os.environ.get('PP_EMAIL_PASS', 'your_app_password')
ADMIN_EMAIL    = os.environ.get('PP_ADMIN_EMAIL', 'admin@example.com')


def get_db():
    conn = sqlite3.connect('placement.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def send_email(to, subject, html_body, attachment_bytes=None, attachment_name=None):
    """Helper: send an email. Silently logs errors so tasks don't crash."""
    try:
        msg = MIMEMultipart('alternative')
        msg['From']    = EMAIL_USER
        msg['To']      = to
        msg['Subject'] = subject
        msg.attach(MIMEText(html_body, 'html'))

        if attachment_bytes and attachment_name:
            part = MIMEBase('application', 'octet-stream')
            part.set_payload(attachment_bytes)
            encoders.encode_base64(part)
            part.add_header('Content-Disposition', f'attachment; filename="{attachment_name}"')
            msg.attach(part)

        with smtplib.SMTP(EMAIL_HOST, EMAIL_PORT) as server:
            server.starttls()
            server.login(EMAIL_USER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_USER, to, msg.as_string())

        print(f'[EMAIL] Sent "{subject}" → {to}')
        return True

    except Exception as e:
        print(f'[EMAIL ERROR] {e}')
        return False


# ── Task 1: CSV Export (user-triggered) ───────────────────────────────────────

@celery.task(bind=True, name='tasks.export_applications_csv')
def export_applications_csv(self, student_user_id):
    """
    Triggered from student dashboard.
    Generates a CSV of their application history and emails it to them.
    """
    db = get_db()

    student = db.execute(
        "SELECT * FROM students WHERE user_id = ?", (student_user_id,)
    ).fetchone()

    if not student:
        return {'status': 'error', 'msg': 'Student not found'}

    rows = db.execute(
        """
        SELECT
            s.id            AS student_id,
            s.name          AS student_name,
            c.name          AS company_name,
            d.drive_name,
            d.job_title,
            a.status        AS application_status,
            a.applied_date,
            a.remark
        FROM applications a
        JOIN students s  ON a.student_id = s.id
        JOIN drives d    ON a.drive_id   = d.id
        JOIN companies c ON d.company_id = c.id
        WHERE a.student_id = ?
        ORDER BY a.applied_date DESC
        """,
        (student['id'],)
    ).fetchall()

    # Build CSV in memory
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        'Student ID', 'Student Name', 'Company', 'Drive Name',
        'Job Title', 'Status', 'Applied Date', 'Remark'
    ])
    for r in rows:
        writer.writerow([
            r['student_id'], r['student_name'], r['company_name'],
            r['drive_name'], r['job_title'], r['application_status'],
            r['applied_date'], r['remark'] or ''
        ])

    csv_bytes = output.getvalue().encode('utf-8')
    filename  = f"applications_{student['name'].replace(' ','_')}_{date.today()}.csv"

    html_body = f"""
    <h3>Your Application History Export</h3>
    <p>Hi {student['name']},</p>
    <p>Your placement application history export is ready. Please find the CSV attached.</p>
    <p>Total applications: <strong>{len(rows)}</strong></p>
    <br><p>— PlacePro Team</p>
    """

    sent = send_email(
        to=student['email'],
        subject='PlacePro — Your Application History Export',
        html_body=html_body,
        attachment_bytes=csv_bytes,
        attachment_name=filename
    )

    return {
        'status': 'done' if sent else 'email_failed',
        'rows': len(rows),
        'filename': filename
    }


# ── Task 2: Daily Deadline Reminders (scheduled) ──────────────────────────────

@celery.task(name='tasks.send_deadline_reminders')
def send_deadline_reminders():
    """
    Runs daily. Finds drives whose deadline is within the next 3 days
    and emails every student who hasn't applied yet.
    """
    db      = get_db()
    today   = date.today()
    in3days = today + timedelta(days=3)

    upcoming_drives = db.execute(
        """
        SELECT d.*, c.name as company_name
        FROM drives d
        JOIN companies c ON d.company_id = c.id
        WHERE d.status = 'approved'
          AND d.deadline BETWEEN ? AND ?
        """,
        (str(today), str(in3days))
    ).fetchall()

    if not upcoming_drives:
        print('[REMINDER] No upcoming drives in next 3 days')
        return {'reminders_sent': 0}

    students = db.execute(
        "SELECT s.*, u.username FROM students s JOIN users u ON s.user_id = u.id "
        "WHERE s.is_blacklisted = 0 AND s.email IS NOT NULL"
    ).fetchall()

    sent_count = 0
    for student in students:
        # Drives this student hasn't applied to yet
        applied_ids = {
            r['drive_id'] for r in db.execute(
                "SELECT drive_id FROM applications WHERE student_id = ?",
                (student['id'],)
            ).fetchall()
        }

        not_applied = [d for d in upcoming_drives if d['id'] not in applied_ids]
        if not not_applied:
            continue

        drive_rows = ''.join([
            f"<tr><td>{d['company_name']}</td><td>{d['job_title']}</td>"
            f"<td style='color:red'><strong>{d['deadline']}</strong></td></tr>"
            for d in not_applied
        ])

        html_body = f"""
        <h3>⏰ Upcoming Placement Drive Deadlines</h3>
        <p>Hi {student['name']},</p>
        <p>The following drives are closing soon — don't miss out!</p>
        <table border="1" cellpadding="8" cellspacing="0" style="border-collapse:collapse">
          <tr style="background:#f0f0f0">
            <th>Company</th><th>Job Title</th><th>Deadline</th>
          </tr>
          {drive_rows}
        </table>
        <br><p>Log in to <strong>PlacePro</strong> to apply now.</p>
        <p>— PlacePro Placement Cell</p>
        """

        if send_email(student['email'], '⏰ PlacePro — Drive Deadlines Approaching', html_body):
            sent_count += 1

    print(f'[REMINDER] Sent {sent_count} reminder emails')
    return {'reminders_sent': sent_count}


# ── Task 3: Monthly Activity Report (scheduled) ───────────────────────────────

@celery.task(name='tasks.send_monthly_report')
def send_monthly_report():
    """
    Runs on the 1st of every month.
    Generates an HTML report and emails it to admin.
    """
    db    = get_db()
    today = date.today()
    # First day of this month
    first = today.replace(day=1)
    # First day of last month
    if first.month == 1:
        last_month_start = first.replace(year=first.year - 1, month=12)
    else:
        last_month_start = first.replace(month=first.month - 1)
    last_month_end = first  # exclusive

    month_label = last_month_start.strftime('%B %Y')

    # Stats for last month
    drives_count = db.execute(
        "SELECT COUNT(*) FROM drives WHERE status != 'pending' "
        "AND rowid IN (SELECT rowid FROM drives WHERE date(deadline) >= ? AND date(deadline) < ?)",
        (str(last_month_start), str(last_month_end))
    ).fetchone()[0]

    apps_count = db.execute(
        "SELECT COUNT(*) FROM applications WHERE applied_date >= ? AND applied_date < ?",
        (str(last_month_start), str(last_month_end))
    ).fetchone()[0]

    selected_count = db.execute(
        "SELECT COUNT(*) FROM applications WHERE status = 'Selected' "
        "AND applied_date >= ? AND applied_date < ?",
        (str(last_month_start), str(last_month_end))
    ).fetchone()[0]

    shortlisted_count = db.execute(
        "SELECT COUNT(*) FROM applications WHERE status = 'Shortlisted' "
        "AND applied_date >= ? AND applied_date < ?",
        (str(last_month_start), str(last_month_end))
    ).fetchone()[0]

    total_students  = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    total_companies = db.execute("SELECT COUNT(*) FROM companies WHERE approval_status='approved'").fetchone()[0]

    # Top companies by selection
    top_companies = db.execute(
        """
        SELECT c.name, COUNT(a.id) as selected
        FROM applications a
        JOIN drives d ON a.drive_id = d.id
        JOIN companies c ON d.company_id = c.id
        WHERE a.status = 'Selected'
          AND a.applied_date >= ? AND a.applied_date < ?
        GROUP BY c.id ORDER BY selected DESC LIMIT 5
        """,
        (str(last_month_start), str(last_month_end))
    ).fetchall()

    top_rows = ''.join([
        f"<tr><td>{r['name']}</td><td><strong>{r['selected']}</strong></td></tr>"
        for r in top_companies
    ]) or '<tr><td colspan="2">No selections this month</td></tr>'

    html_body = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <style>
        body {{ font-family: Arial, sans-serif; color: #333; max-width: 700px; margin: auto; }}
        h1   {{ background: #0f172a; color: #fff; padding: 20px; border-radius: 8px 8px 0 0; margin-bottom: 0; }}
        .sub {{ background: #1e3a5f; color: #94a3b8; padding: 8px 20px; font-size: 13px; border-radius: 0 0 8px 8px; margin-bottom: 24px; }}
        .stat-grid {{ display: flex; gap: 12px; flex-wrap: wrap; margin-bottom: 24px; }}
        .stat-box  {{ flex: 1; min-width: 120px; background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px; text-align: center; }}
        .stat-box .num   {{ font-size: 2rem; font-weight: 800; color: #0f172a; }}
        .stat-box .label {{ font-size: 0.8rem; color: #64748b; }}
        table {{ width: 100%; border-collapse: collapse; margin-bottom: 24px; }}
        th    {{ background: #f1f5f9; padding: 10px; text-align: left; border: 1px solid #e2e8f0; }}
        td    {{ padding: 10px; border: 1px solid #e2e8f0; }}
        .footer {{ color: #94a3b8; font-size: 12px; text-align: center; margin-top: 32px; }}
      </style>
    </head>
    <body>
      <h1>📊 Monthly Placement Report</h1>
      <div class="sub">GNITS Placement Portal — {month_label}</div>

      <div class="stat-grid">
        <div class="stat-box"><div class="num">{drives_count}</div><div class="label">Drives This Month</div></div>
        <div class="stat-box"><div class="num">{apps_count}</div><div class="label">Applications</div></div>
        <div class="stat-box"><div class="num">{shortlisted_count}</div><div class="label">Shortlisted</div></div>
        <div class="stat-box"><div class="num">{selected_count}</div><div class="label">Selected</div></div>
        <div class="stat-box"><div class="num">{total_students}</div><div class="label">Total Students</div></div>
        <div class="stat-box"><div class="num">{total_companies}</div><div class="label">Active Companies</div></div>
      </div>

      <h3>🏆 Top Hiring Companies ({month_label})</h3>
      <table>
        <tr><th>Company</th><th>Students Selected</th></tr>
        {top_rows}
      </table>

      <div class="footer">
        Generated automatically by PlacePro on {today}.<br>
        GNITS Placement Cell
      </div>
    </body>
    </html>
    """

    sent = send_email(
        to=ADMIN_EMAIL,
        subject=f'PlacePro — Monthly Report: {month_label}',
        html_body=html_body
    )

    print(f'[MONTHLY REPORT] {"Sent" if sent else "Failed"} for {month_label}')
    return {'status': 'done' if sent else 'email_failed', 'month': month_label}
