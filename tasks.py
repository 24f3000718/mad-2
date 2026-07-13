"""
tasks.py — All Celery background jobs
1. export_applications_csv  — user-triggered, emails CSV to student
2. send_deadline_reminders  — daily, emails students about upcoming deadlines
3. send_monthly_report      — monthly, emails admin HTML report

Set environment variables before running:
  PP_EMAIL        your Gmail address
  PP_EMAIL_PASS   Gmail App Password (not your real password)
  PP_ADMIN_EMAIL  where to send monthly reports
"""

from celery_app import celery
import sqlite3, csv, io, os, smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from datetime import date, timedelta

EMAIL_HOST   = 'smtp.gmail.com'
EMAIL_PORT   = 587
EMAIL_USER   = os.environ.get('PP_EMAIL', 'your_email@gmail.com')
EMAIL_PASS   = os.environ.get('PP_EMAIL_PASS', 'your_app_password')
ADMIN_EMAIL  = os.environ.get('PP_ADMIN_EMAIL', 'admin@example.com')


def get_db():
    conn = sqlite3.connect('placement.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def send_email(to, subject, html_body, attachment_bytes=None, attachment_name=None):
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
        with smtplib.SMTP(EMAIL_HOST, EMAIL_PORT) as s:
            s.starttls()
            s.login(EMAIL_USER, EMAIL_PASS)
            s.sendmail(EMAIL_USER, to, msg.as_string())
        print(f'[EMAIL OK] {subject} → {to}')
        return True
    except Exception as e:
        print(f'[EMAIL ERR] {e}')
        return False


# ── Task 1: CSV Export ────────────────────────────────────────────────────────

@celery.task(bind=True, name='tasks.export_applications_csv')
def export_applications_csv(self, student_user_id):
    db = get_db()
    st = db.execute("SELECT * FROM students WHERE user_id=?", (student_user_id,)).fetchone()
    if not st:
        return {'status': 'error', 'msg': 'Student not found'}

    rows = db.execute("""
        SELECT s.id as student_id, s.name as student_name,
               c.name as company_name, d.drive_name, d.job_title,
               a.status as application_status, a.applied_date, a.remark
        FROM applications a
        JOIN students s  ON a.student_id = s.id
        JOIN drives d    ON a.drive_id   = d.id
        JOIN companies c ON d.company_id = c.id
        WHERE a.student_id = ?
        ORDER BY a.applied_date DESC
    """, (st['id'],)).fetchall()

    out = io.StringIO()
    w   = csv.writer(out)
    w.writerow(['Student ID','Student Name','Company','Drive Name','Job Title','Status','Applied Date','Remark'])
    for r in rows:
        w.writerow([r['student_id'], r['student_name'], r['company_name'],
                    r['drive_name'], r['job_title'], r['application_status'],
                    r['applied_date'], r['remark'] or ''])

    fname    = f"applications_{st['name'].replace(' ','_')}_{date.today()}.csv"
    csv_bytes = out.getvalue().encode('utf-8')

    html = f"""
    <h3>Your Application History Export — PlacePro</h3>
    <p>Hi {st['name']},</p>
    <p>Your placement history CSV is attached. Total records: <strong>{len(rows)}</strong></p>
    <p>— PlacePro Placement Cell</p>
    """
    sent = send_email(st['email'], 'PlacePro — Application History Export', html, csv_bytes, fname)
    return {'status': 'done' if sent else 'email_failed', 'rows': len(rows)}


# ── Task 2: Daily Deadline Reminders ─────────────────────────────────────────

@celery.task(name='tasks.send_deadline_reminders')
def send_deadline_reminders():
    db      = get_db()
    today   = date.today()
    in3days = today + timedelta(days=3)

    drives = db.execute(
        "SELECT d.*,c.name as company_name FROM drives d JOIN companies c ON d.company_id=c.id "
        "WHERE d.status='approved' AND d.deadline BETWEEN ? AND ?",
        (str(today), str(in3days))
    ).fetchall()

    if not drives:
        return {'sent': 0}

    students = db.execute(
        "SELECT * FROM students WHERE is_blacklisted=0 AND email IS NOT NULL"
    ).fetchall()

    sent = 0
    for st in students:
        applied = {r['drive_id'] for r in db.execute(
            "SELECT drive_id FROM applications WHERE student_id=?", (st['id'],)
        ).fetchall()}
        pending = [d for d in drives if d['id'] not in applied]
        if not pending:
            continue
        rows_html = ''.join(
            f"<tr><td>{d['company_name']}</td><td>{d['job_title']}</td>"
            f"<td style='color:red'><b>{d['deadline']}</b></td></tr>"
            for d in pending
        )
        html = f"""
        <h3>⏰ Placement Drive Deadlines Approaching</h3>
        <p>Hi {st['name']}, these drives close soon — apply now!</p>
        <table border="1" cellpadding="8" style="border-collapse:collapse">
          <tr style="background:#f0f0f0"><th>Company</th><th>Job</th><th>Deadline</th></tr>
          {rows_html}
        </table>
        <p>Log in to PlacePro to apply.</p>
        """
        if send_email(st['email'], '⏰ PlacePro — Upcoming Drive Deadlines', html):
            sent += 1
    return {'sent': sent}


# ── Task 3: Monthly Activity Report ──────────────────────────────────────────

@celery.task(name='tasks.send_monthly_report')
def send_monthly_report():
    db    = get_db()
    today = date.today()
    first = today.replace(day=1)
    if first.month == 1:
        lm_start = first.replace(year=first.year-1, month=12)
    else:
        lm_start = first.replace(month=first.month-1)
    lm_end   = first
    label    = lm_start.strftime('%B %Y')

    def q(sql, *args):
        return db.execute(sql, args).fetchone()[0]

    drives_done  = q("SELECT COUNT(*) FROM drives WHERE status!='pending' AND deadline>=? AND deadline<?", str(lm_start), str(lm_end))
    apps_total   = q("SELECT COUNT(*) FROM applications WHERE applied_date>=? AND applied_date<?", str(lm_start), str(lm_end))
    selected     = q("SELECT COUNT(*) FROM applications WHERE status='Selected' AND applied_date>=? AND applied_date<?", str(lm_start), str(lm_end))
    shortlisted  = q("SELECT COUNT(*) FROM applications WHERE status='Shortlisted' AND applied_date>=? AND applied_date<?", str(lm_start), str(lm_end))
    total_stu    = q("SELECT COUNT(*) FROM students", )
    total_co     = q("SELECT COUNT(*) FROM companies WHERE approval_status='approved'")

    top = db.execute("""
        SELECT c.name, COUNT(a.id) as cnt
        FROM applications a JOIN drives d ON a.drive_id=d.id JOIN companies c ON d.company_id=c.id
        WHERE a.status='Selected' AND a.applied_date>=? AND a.applied_date<?
        GROUP BY c.id ORDER BY cnt DESC LIMIT 5
    """, (str(lm_start), str(lm_end))).fetchall()

    top_rows = ''.join(f"<tr><td>{r['name']}</td><td><b>{r['cnt']}</b></td></tr>" for r in top) \
               or '<tr><td colspan="2">No selections this month</td></tr>'

    html = f"""<!DOCTYPE html><html><head><style>
    body{{font-family:Arial,sans-serif;color:#333;max-width:700px;margin:auto;padding:20px}}
    h1{{background:#0f172a;color:#fff;padding:20px;border-radius:8px;margin-bottom:4px}}
    .sub{{background:#1e3a5f;color:#94a3b8;padding:8px 20px;border-radius:0 0 8px 8px;font-size:13px;margin-bottom:24px}}
    .grid{{display:flex;flex-wrap:wrap;gap:12px;margin-bottom:24px}}
    .box{{flex:1;min-width:120px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:16px;text-align:center}}
    .num{{font-size:2rem;font-weight:800;color:#0f172a}}.lbl{{font-size:.8rem;color:#64748b}}
    table{{width:100%;border-collapse:collapse;margin-bottom:24px}}
    th{{background:#f1f5f9;padding:10px;border:1px solid #e2e8f0;text-align:left}}
    td{{padding:10px;border:1px solid #e2e8f0}}
    .foot{{color:#94a3b8;font-size:12px;text-align:center;margin-top:32px}}
    </style></head><body>
    <h1>📊 Monthly Placement Report</h1>
    <div class="sub">GNITS PlacePro — {label}</div>
    <div class="grid">
      <div class="box"><div class="num">{drives_done}</div><div class="lbl">Drives</div></div>
      <div class="box"><div class="num">{apps_total}</div><div class="lbl">Applications</div></div>
      <div class="box"><div class="num">{shortlisted}</div><div class="lbl">Shortlisted</div></div>
      <div class="box"><div class="num">{selected}</div><div class="lbl">Selected</div></div>
      <div class="box"><div class="num">{total_stu}</div><div class="lbl">Total Students</div></div>
      <div class="box"><div class="num">{total_co}</div><div class="lbl">Active Companies</div></div>
    </div>
    <h3>🏆 Top Hiring Companies</h3>
    <table><tr><th>Company</th><th>Selected</th></tr>{top_rows}</table>
    <div class="foot">Auto-generated by PlacePro on {today} · GNITS Placement Cell</div>
    </body></html>"""

    sent = send_email(ADMIN_EMAIL, f'PlacePro — Monthly Report: {label}', html)
    return {'status': 'done' if sent else 'failed', 'month': label}
