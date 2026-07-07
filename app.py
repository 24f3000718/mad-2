from flask import Flask, request, session, jsonify, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from flask_caching import Cache
from functools import wraps
from datetime import date
import sqlite3
import os

app = Flask(__name__, static_folder='static', static_url_path='/static')
app.secret_key = 'placement_portal_2024'

UPLOAD_FOLDER = os.path.join('static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# ── Redis Cache ───────────────────────────────────────────────────────────────
app.config['CACHE_TYPE']            = 'RedisCache'
app.config['CACHE_REDIS_URL']       = 'redis://localhost:6379/0'
app.config['CACHE_DEFAULT_TIMEOUT'] = 300   # 5 minutes default

cache = Cache(app)

# ─── DB ───────────────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect('placement.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    db = get_db()
    db.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password TEXT NOT NULL,
            role TEXT NOT NULL,
            is_active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE,
            name TEXT,
            email TEXT,
            phone TEXT,
            department TEXT,
            cgpa REAL,
            resume_path TEXT,
            is_blacklisted INTEGER DEFAULT 0,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE,
            name TEXT,
            hr_contact TEXT,
            website TEXT,
            approval_status TEXT DEFAULT 'pending',
            is_blacklisted INTEGER DEFAULT 0,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS drives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER NOT NULL,
            drive_name TEXT,
            job_title TEXT,
            job_description TEXT,
            eligibility TEXT,
            deadline TEXT,
            salary TEXT,
            location TEXT,
            interview_type TEXT DEFAULT 'In-person',
            status TEXT DEFAULT 'pending',
            FOREIGN KEY(company_id) REFERENCES companies(id)
        );

        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            drive_id INTEGER NOT NULL,
            applied_date TEXT,
            status TEXT DEFAULT 'Applied',
            remark TEXT,
            UNIQUE(student_id, drive_id),
            FOREIGN KEY(student_id) REFERENCES students(id),
            FOREIGN KEY(drive_id) REFERENCES drives(id)
        );
    ''')

    # Create admin if not exists
    existing = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()
    if not existing:
        db.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            ('admin', generate_password_hash('admin123'), 'admin')
        )
        print("Admin created — username: admin, password: admin123")

    db.commit()
    db.close()


# ─── AUTH HELPERS ─────────────────────────────────────────────────────────────

def login_required(role=None):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            if 'user_id' not in session:
                return jsonify({'error': 'Not authenticated'}), 401
            if role and session.get('role') != role:
                return jsonify({'error': 'Access denied'}), 403
            return f(*args, **kwargs)
        return wrapper
    return decorator


def row_to_dict(row):
    return dict(row) if row else None


def rows_to_list(rows):
    return [dict(r) for r in rows]


# ─── ENTRY POINT (serve Vue app) ──────────────────────────────────────────────

@app.route('/')
@app.route('/<path:path>')
def index(path=''):
    # All non-API routes serve the Vue SPA
    if path.startswith('api/') or path.startswith('static/'):
        return jsonify({'error': 'Not found'}), 404
    return send_from_directory('static', 'index.html')


# ─── AUTH ROUTES ──────────────────────────────────────────────────────────────

@app.route('/api/login', methods=['POST'])
def api_login():
    data = request.get_json()
    username = data.get('username', '').strip()
    password = data.get('password', '')

    if not username or not password:
        return jsonify({'error': 'Username and password required'}), 400

    db = get_db()
    user = db.execute(
        "SELECT * FROM users WHERE username = ?", (username,)
    ).fetchone()

    if not user or not check_password_hash(user['password'], password):
        return jsonify({'error': 'Invalid username or password'}), 401

    if not user['is_active']:
        return jsonify({'error': 'Account is deactivated'}), 403

    # Company-specific checks
    if user['role'] == 'company':
        company = db.execute(
            "SELECT * FROM companies WHERE user_id = ?", (user['id'],)
        ).fetchone()
        if company['approval_status'] == 'pending':
            return jsonify({'error': 'Your account is pending admin approval'}), 403
        if company['approval_status'] == 'rejected':
            return jsonify({'error': 'Your registration was rejected by admin'}), 403
        if company['is_blacklisted']:
            return jsonify({'error': 'Your account has been blacklisted'}), 403

    # Student-specific checks
    if user['role'] == 'student':
        student = db.execute(
            "SELECT * FROM students WHERE user_id = ?", (user['id'],)
        ).fetchone()
        if student and student['is_blacklisted']:
            return jsonify({'error': 'Your account has been blacklisted'}), 403

    session['user_id'] = user['id']
    session['role'] = user['role']
    session['username'] = user['username']

    return jsonify({
        'message': 'Login successful',
        'role': user['role'],
        'username': user['username'],
        'user_id': user['id']
    })


@app.route('/api/logout', methods=['POST'])
def api_logout():
    session.clear()
    return jsonify({'message': 'Logged out'})


@app.route('/api/me')
def api_me():
    if 'user_id' not in session:
        return jsonify({'authenticated': False}), 401
    return jsonify({
        'authenticated': True,
        'user_id': session['user_id'],
        'role': session['role'],
        'username': session['username']
    })


# ─── REGISTER ─────────────────────────────────────────────────────────────────

@app.route('/api/register/student', methods=['POST'])
def api_register_student():
    data = request.get_json()
    required = ['username', 'password', 'name', 'email', 'phone', 'department', 'cgpa']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'{field} is required'}), 400

    try:
        cgpa = float(data['cgpa'])
        if not (0.0 <= cgpa <= 10.0):
            return jsonify({'error': 'CGPA must be between 0 and 10'}), 400
    except ValueError:
        return jsonify({'error': 'Invalid CGPA'}), 400

    db = get_db()
    try:
        db.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            (data['username'], generate_password_hash(data['password']), 'student')
        )
        user_id = db.execute(
            "SELECT id FROM users WHERE username = ?", (data['username'],)
        ).fetchone()['id']
        db.execute(
            "INSERT INTO students (user_id, name, email, phone, department, cgpa) "
            "VALUES (?,?,?,?,?,?)",
            (user_id, data['name'], data['email'], data['phone'],
             data['department'], cgpa)
        )
        db.commit()
        cache.delete('admin_stats')   # new student → update count
        return jsonify({'message': 'Registered successfully! Please log in.'})
    except sqlite3.IntegrityError:
        return jsonify({'error': 'Username already taken'}), 409


@app.route('/api/register/company', methods=['POST'])
def api_register_company():
    data = request.get_json()
    required = ['username', 'password', 'name', 'hr_contact', 'website']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'{field} is required'}), 400

    db = get_db()
    try:
        db.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            (data['username'], generate_password_hash(data['password']), 'company')
        )
        user_id = db.execute(
            "SELECT id FROM users WHERE username = ?", (data['username'],)
        ).fetchone()['id']
        db.execute(
            "INSERT INTO companies (user_id, name, hr_contact, website) VALUES (?,?,?,?)",
            (user_id, data['name'], data['hr_contact'], data['website'])
        )
        db.commit()
        cache.delete('admin_stats')   # new company → update count
        return jsonify({'message': 'Registration submitted! Wait for admin approval.'})
    except sqlite3.IntegrityError:
        return jsonify({'error': 'Username already taken'}), 409


# ─── ADMIN ROUTES ─────────────────────────────────────────────────────────────

@app.route('/api/admin/stats')
@login_required(role='admin')
@cache.cached(timeout=300, key_prefix='admin_stats')
def api_admin_stats():
    db = get_db()
    stats = {
        'students':     db.execute("SELECT COUNT(*) FROM students").fetchone()[0],
        'companies':    db.execute("SELECT COUNT(*) FROM companies").fetchone()[0],
        'drives':       db.execute("SELECT COUNT(*) FROM drives").fetchone()[0],
        'applications': db.execute("SELECT COUNT(*) FROM applications").fetchone()[0],
    }
    return jsonify(stats)


@app.route('/api/admin/pending-companies')
@login_required(role='admin')
def api_pending_companies():
    db = get_db()
    rows = db.execute(
        "SELECT c.*, u.username FROM companies c JOIN users u ON c.user_id = u.id "
        "WHERE c.approval_status = 'pending'"
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/pending-drives')
@login_required(role='admin')
def api_pending_drives():
    db = get_db()
    rows = db.execute(
        "SELECT d.*, c.name as company_name FROM drives d "
        "JOIN companies c ON d.company_id = c.id WHERE d.status = 'pending'"
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/students')
@login_required(role='admin')
def api_admin_students():
    db = get_db()
    q = request.args.get('q', '').strip()
    if q:
        rows = db.execute(
            "SELECT s.*, u.username FROM students s JOIN users u ON s.user_id = u.id "
            "WHERE s.name LIKE ? OR s.email LIKE ?",
            (f'%{q}%', f'%{q}%')
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT s.*, u.username FROM students s JOIN users u ON s.user_id = u.id"
        ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/companies')
@login_required(role='admin')
def api_admin_companies():
    db = get_db()
    q = request.args.get('q', '').strip()
    if q:
        rows = db.execute(
            "SELECT c.*, u.username FROM companies c JOIN users u ON c.user_id = u.id "
            "WHERE c.name LIKE ?", (f'%{q}%',)
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT c.*, u.username FROM companies c JOIN users u ON c.user_id = u.id"
        ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/applications')
@login_required(role='admin')
def api_admin_applications():
    db = get_db()
    rows = db.execute(
        "SELECT a.*, s.name as student_name, d.job_title, c.name as company_name "
        "FROM applications a "
        "JOIN students s ON a.student_id = s.id "
        "JOIN drives d ON a.drive_id = d.id "
        "JOIN companies c ON d.company_id = c.id"
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/company/<int:company_id>/<action>', methods=['POST'])
@login_required(role='admin')
def api_admin_company_action(company_id, action):
    db = get_db()
    valid_actions = ['approve', 'reject', 'blacklist', 'unblacklist']
    if action not in valid_actions:
        return jsonify({'error': 'Invalid action'}), 400

    if action == 'approve':
        db.execute("UPDATE companies SET approval_status='approved' WHERE id=?", (company_id,))
    elif action == 'reject':
        db.execute("UPDATE companies SET approval_status='rejected' WHERE id=?", (company_id,))
    elif action == 'blacklist':
        db.execute("UPDATE companies SET is_blacklisted=1 WHERE id=?", (company_id,))
        db.execute("UPDATE drives SET status='closed' WHERE company_id=?", (company_id,))
    elif action == 'unblacklist':
        db.execute("UPDATE companies SET is_blacklisted=0 WHERE id=?", (company_id,))
    db.commit()
    return jsonify({'message': f'Company {action}d successfully'})


@app.route('/api/admin/drive/<int:drive_id>/<action>', methods=['POST'])
@login_required(role='admin')
def api_admin_drive_action(drive_id, action):
    db = get_db()
    if action == 'approve':
        db.execute("UPDATE drives SET status='approved' WHERE id=?", (drive_id,))
    elif action == 'reject':
        db.execute("UPDATE drives SET status='rejected' WHERE id=?", (drive_id,))
    else:
        return jsonify({'error': 'Invalid action'}), 400
    db.commit()
    cache.delete('approved_drives')   # invalidate drives cache
    cache.delete('admin_stats')       # invalidate stats cache
    return jsonify({'message': f'Drive {action}d successfully'})


@app.route('/api/admin/student/<int:student_id>/<action>', methods=['POST'])
@login_required(role='admin')
def api_admin_student_action(student_id, action):
    db = get_db()
    if action == 'blacklist':
        db.execute("UPDATE students SET is_blacklisted=1 WHERE id=?", (student_id,))
    elif action == 'unblacklist':
        db.execute("UPDATE students SET is_blacklisted=0 WHERE id=?", (student_id,))
    else:
        return jsonify({'error': 'Invalid action'}), 400
    db.commit()
    return jsonify({'message': f'Student {action}d successfully'})


# ─── COMPANY ROUTES ───────────────────────────────────────────────────────────

@app.route('/api/company/profile')
@login_required(role='company')
def api_company_profile():
    db = get_db()
    company = db.execute(
        "SELECT * FROM companies WHERE user_id = ?", (session['user_id'],)
    ).fetchone()
    return jsonify(row_to_dict(company))


@app.route('/api/company/drives')
@login_required(role='company')
def api_company_drives():
    db = get_db()
    company = db.execute(
        "SELECT id FROM companies WHERE user_id = ?", (session['user_id'],)
    ).fetchone()
    rows = db.execute(
        "SELECT d.*, COUNT(a.id) as applicant_count "
        "FROM drives d LEFT JOIN applications a ON d.id = a.drive_id "
        "WHERE d.company_id = ? GROUP BY d.id ORDER BY d.id DESC",
        (company['id'],)
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/company/drives', methods=['POST'])
@login_required(role='company')
def api_create_drive():
    db = get_db()
    company = db.execute(
        "SELECT * FROM companies WHERE user_id = ?", (session['user_id'],)
    ).fetchone()

    if company['approval_status'] != 'approved':
        return jsonify({'error': 'You must be approved by admin before creating drives'}), 403

    data = request.get_json()
    required = ['drive_name', 'job_title', 'job_description', 'eligibility', 'deadline']
    for field in required:
        if not data.get(field):
            return jsonify({'error': f'{field} is required'}), 400

    db.execute(
        "INSERT INTO drives (company_id, drive_name, job_title, job_description, "
        "eligibility, deadline, salary, location, interview_type) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (company['id'], data['drive_name'], data['job_title'], data['job_description'],
         data['eligibility'], data['deadline'],
         data.get('salary', ''), data.get('location', ''),
         data.get('interview_type', 'In-person'))
    )
    db.commit()
    cache.delete('admin_stats')   # new drive → update count
    return jsonify({'message': 'Drive submitted for admin approval'})


@app.route('/api/company/drives/<int:drive_id>/close', methods=['POST'])
@login_required(role='company')
def api_close_drive(drive_id):
    db = get_db()
    company = db.execute(
        "SELECT id FROM companies WHERE user_id = ?", (session['user_id'],)
    ).fetchone()
    db.execute(
        "UPDATE drives SET status='closed' WHERE id=? AND company_id=?",
        (drive_id, company['id'])
    )
    db.commit()
    return jsonify({'message': 'Drive closed'})


@app.route('/api/company/drives/<int:drive_id>/applicants')
@login_required(role='company')
def api_drive_applicants(drive_id):
    db = get_db()
    company = db.execute(
        "SELECT id FROM companies WHERE user_id = ?", (session['user_id'],)
    ).fetchone()
    drive = db.execute(
        "SELECT * FROM drives WHERE id=? AND company_id=?",
        (drive_id, company['id'])
    ).fetchone()
    if not drive:
        return jsonify({'error': 'Drive not found'}), 404

    applicants = db.execute(
        "SELECT a.*, s.name, s.department, s.cgpa, s.email, s.resume_path "
        "FROM applications a JOIN students s ON a.student_id = s.id "
        "WHERE a.drive_id = ?", (drive_id,)
    ).fetchall()
    return jsonify({
        'drive': row_to_dict(drive),
        'applicants': rows_to_list(applicants)
    })


@app.route('/api/company/application/<int:app_id>', methods=['PATCH'])
@login_required(role='company')
def api_update_application(app_id):
    db = get_db()
    data = request.get_json()
    new_status = data.get('status')
    remark = data.get('remark', '')

    valid_statuses = ['Applied', 'Shortlisted', 'Selected', 'Rejected']
    if new_status not in valid_statuses:
        return jsonify({'error': 'Invalid status'}), 400

    db.execute(
        "UPDATE applications SET status=?, remark=? WHERE id=?",
        (new_status, remark, app_id)
    )
    db.commit()
    return jsonify({'message': f'Application marked as {new_status}'})


# ─── STUDENT ROUTES ───────────────────────────────────────────────────────────

@app.route('/api/student/profile')
@login_required(role='student')
def api_student_profile():
    db = get_db()
    student = db.execute(
        "SELECT * FROM students WHERE user_id = ?", (session['user_id'],)
    ).fetchone()
    return jsonify(row_to_dict(student))


@app.route('/api/student/profile', methods=['PATCH'])
@login_required(role='student')
def api_update_profile():
    db = get_db()
    data = request.get_json()

    try:
        cgpa = float(data.get('cgpa', 0))
        if not (0.0 <= cgpa <= 10.0):
            return jsonify({'error': 'CGPA must be between 0 and 10'}), 400
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid CGPA'}), 400

    db.execute(
        "UPDATE students SET name=?, email=?, phone=?, department=?, cgpa=? WHERE user_id=?",
        (data.get('name'), data.get('email'), data.get('phone'),
         data.get('department'), cgpa, session['user_id'])
    )
    db.commit()
    return jsonify({'message': 'Profile updated'})


@app.route('/api/student/resume', methods=['POST'])
@login_required(role='student')
def api_upload_resume():
    if 'resume' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400
    file = request.files['resume']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400

    filename = secure_filename(f"resume_{session['user_id']}_{file.filename}")
    filepath = os.path.join(UPLOAD_FOLDER, filename)
    file.save(filepath)

    db = get_db()
    db.execute(
        "UPDATE students SET resume_path=? WHERE user_id=?",
        (f'static/uploads/{filename}', session['user_id'])
    )
    db.commit()
    return jsonify({'message': 'Resume uploaded', 'resume_path': f'static/uploads/{filename}'})


def get_approved_drives():
    """Cached helper — returns approved drives list (cache shared across students)."""
    cached = cache.get('approved_drives')
    if cached is not None:
        return cached
    db = get_db()
    drives = rows_to_list(db.execute(
        "SELECT d.*, c.name as company_name FROM drives d "
        "JOIN companies c ON d.company_id = c.id "
        "WHERE d.status = 'approved' AND c.is_blacklisted = 0 "
        "ORDER BY d.id DESC"
    ).fetchall())
    cache.set('approved_drives', drives, timeout=600)  # 10 min
    return drives


@app.route('/api/student/drives')
@login_required(role='student')
def api_student_drives():
    db = get_db()
    student = db.execute(
        "SELECT id FROM students WHERE user_id = ?", (session['user_id'],)
    ).fetchone()

    drives = get_approved_drives()

    applied_ids = [
        row['drive_id'] for row in db.execute(
            "SELECT drive_id FROM applications WHERE student_id = ?", (student['id'],)
        ).fetchall()
    ]

    return jsonify({
        'drives': drives,
        'applied_ids': applied_ids
    })


@app.route('/api/student/drives/<int:drive_id>')
@login_required(role='student')
def api_drive_detail(drive_id):
    db = get_db()
    student = db.execute(
        "SELECT id FROM students WHERE user_id = ?", (session['user_id'],)
    ).fetchone()

    drive = db.execute(
        "SELECT d.*, c.name as company_name FROM drives d "
        "JOIN companies c ON d.company_id = c.id WHERE d.id = ?",
        (drive_id,)
    ).fetchone()

    if not drive:
        return jsonify({'error': 'Drive not found'}), 404

    already_applied = db.execute(
        "SELECT 1 FROM applications WHERE student_id=? AND drive_id=?",
        (student['id'], drive_id)
    ).fetchone() is not None

    return jsonify({
        'drive': row_to_dict(drive),
        'already_applied': already_applied
    })


@app.route('/api/student/apply/<int:drive_id>', methods=['POST'])
@login_required(role='student')
def api_apply_drive(drive_id):
    db = get_db()
    student = db.execute(
        "SELECT * FROM students WHERE user_id = ?", (session['user_id'],)
    ).fetchone()

    # Eligibility check
    drive = db.execute("SELECT * FROM drives WHERE id=?", (drive_id,)).fetchone()
    if not drive or drive['status'] != 'approved':
        return jsonify({'error': 'Drive not available'}), 400

    try:
        db.execute(
            "INSERT INTO applications (student_id, drive_id, applied_date, status) "
            "VALUES (?,?,?,?)",
            (student['id'], drive_id, str(date.today()), 'Applied')
        )
        db.commit()
        return jsonify({'message': 'Application submitted!'})
    except sqlite3.IntegrityError:
        return jsonify({'error': 'You have already applied for this drive'}), 409


@app.route('/api/student/applications')
@login_required(role='student')
def api_student_applications():
    db = get_db()
    student = db.execute(
        "SELECT id FROM students WHERE user_id = ?", (session['user_id'],)
    ).fetchone()
    rows = db.execute(
        "SELECT a.*, d.job_title, d.drive_name, c.name as company_name "
        "FROM applications a "
        "JOIN drives d ON a.drive_id = d.id "
        "JOIN companies c ON d.company_id = c.id "
        "WHERE a.student_id = ? ORDER BY a.applied_date DESC",
        (student['id'],)
    ).fetchall()
    return jsonify(rows_to_list(rows))


# ─── ASYNC JOBS ───────────────────────────────────────────────────────────────

@app.route('/api/student/export-csv', methods=['POST'])
@login_required(role='student')
def api_export_csv():
    """Triggers the CSV export background task for the logged-in student."""
    try:
        from tasks import export_applications_csv
        task = export_applications_csv.delay(session['user_id'])
        return jsonify({
            'message': 'Export started! You will receive an email with the CSV shortly.',
            'task_id': task.id
        })
    except Exception as e:
        return jsonify({'error': f'Could not start export: {str(e)}'}), 500


@app.route('/api/student/export-status/<task_id>')
@login_required(role='student')
def api_export_status(task_id):
    """Poll task status from Celery."""
    try:
        from celery_app import celery
        result = celery.AsyncResult(task_id)
        return jsonify({
            'state':  result.state,
            'result': result.result if result.ready() else None
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ─── STATIC FILE SERVING ──────────────────────────────────────────────────────

@app.route('/static/uploads/<path:filename>')
def serve_upload(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


# ─── MAIN ─────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    init_db()
    app.run(debug=True)
