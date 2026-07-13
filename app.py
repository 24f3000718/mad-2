"""
PlacePro — app.py
Complete Flask JSON API (Days 1–6)
- Session-based auth with role-based access control
- Redis caching on hot endpoints
- All admin / company / student routes
- Resume upload
- CSV export trigger
"""

from flask import Flask, request, session, jsonify, send_from_directory
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from functools import wraps
from datetime import date
import sqlite3
import os

app = Flask(__name__, static_folder='static', static_url_path='/static')
app.secret_key = os.environ.get('PP_SECRET', 'placepro_secret_2025')

UPLOAD_FOLDER = os.path.join('static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# ── Simple in-memory cache (no Redis needed) ──────────────────────────────────
try:
    from flask_caching import Cache
    app.config['CACHE_TYPE'] = 'SimpleCache'
    app.config['CACHE_DEFAULT_TIMEOUT'] = 300
    cache = Cache(app)
    print('[CACHE] SimpleCache active')
except ImportError:
    class _DummyCache:
        def get(self, k): return None
        def set(self, k, v, timeout=None): pass
        def delete(self, k): pass
    cache = _DummyCache()
    print('[CACHE] No caching available')


# ─── DATABASE ─────────────────────────────────────────────────────────────────

def get_db():
    conn = sqlite3.connect('placement.db', timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    db = get_db()
    db.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            username  TEXT UNIQUE NOT NULL,
            password  TEXT NOT NULL,
            role      TEXT NOT NULL CHECK(role IN ('admin','company','student')),
            is_active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS students (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id       INTEGER UNIQUE,
            name          TEXT,
            email         TEXT,
            phone         TEXT,
            department    TEXT,
            cgpa          REAL,
            batch_year    INTEGER,
            resume_path   TEXT,
            is_blacklisted INTEGER DEFAULT 0,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS companies (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id         INTEGER UNIQUE,
            name            TEXT,
            hr_contact      TEXT,
            website         TEXT,
            description     TEXT,
            approval_status TEXT DEFAULT 'pending',
            is_blacklisted  INTEGER DEFAULT 0,
            FOREIGN KEY(user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS drives (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id     INTEGER NOT NULL,
            drive_name     TEXT,
            job_title      TEXT,
            job_description TEXT,
            eligibility    TEXT,
            min_cgpa       REAL DEFAULT 0.0,
            departments    TEXT DEFAULT 'ALL',
            batch_year     INTEGER,
            deadline       TEXT,
            salary         TEXT,
            location       TEXT,
            interview_type TEXT DEFAULT 'In-person',
            status         TEXT DEFAULT 'pending',
            created_at     TEXT DEFAULT (date('now')),
            FOREIGN KEY(company_id) REFERENCES companies(id)
        );

        CREATE TABLE IF NOT EXISTS applications (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id   INTEGER NOT NULL,
            drive_id     INTEGER NOT NULL,
            applied_date TEXT,
            status       TEXT DEFAULT 'Applied',
            remark       TEXT,
            UNIQUE(student_id, drive_id),
            FOREIGN KEY(student_id) REFERENCES students(id),
            FOREIGN KEY(drive_id)   REFERENCES drives(id)
        );
    ''')

    # Create admin if not exists
    existing = db.execute("SELECT id FROM users WHERE role='admin'").fetchone()
    if not existing:
        db.execute(
            "INSERT INTO users (username, password, role) VALUES (?, ?, ?)",
            ('admin', generate_password_hash('admin123'), 'admin')
        )
        print('[INIT] Admin created — username: admin, password: admin123')

    db.commit()
    db.close()


# ─── HELPERS ──────────────────────────────────────────────────────────────────

def row_to_dict(row):
    return dict(row) if row else None

def rows_to_list(rows):
    return [dict(r) for r in rows]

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

def invalidate_cache(*keys):
    for k in keys:
        try:
            cache.delete(k)
        except Exception:
            pass


# ─── ENTRY POINT ──────────────────────────────────────────────────────────────

@app.route('/')
def index():
    return send_from_directory('static', 'index.html')


@app.route('/<path:path>')
def catch_all(path):
    if path.startswith('api/') or path.startswith('static/'):
        return jsonify({'error': 'Not found'}), 404
    return send_from_directory('static', 'index.html')


# ─── AUTH ─────────────────────────────────────────────────────────────────────

@app.route('/api/login', methods=['POST'])
def api_login():
    data     = request.get_json() or {}
    username = data.get('username', '').strip()
    password = data.get('password', '')

    if not username or not password:
        return jsonify({'error': 'Username and password required'}), 400

    db   = get_db()
    user = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()

    if not user or not check_password_hash(user['password'], password):
        return jsonify({'error': 'Invalid username or password'}), 401
    if not user['is_active']:
        return jsonify({'error': 'Account is deactivated'}), 403

    if user['role'] == 'company':
        co = db.execute("SELECT * FROM companies WHERE user_id=?", (user['id'],)).fetchone()
        if co['approval_status'] == 'pending':
            return jsonify({'error': 'Account pending admin approval'}), 403
        if co['approval_status'] == 'rejected':
            return jsonify({'error': 'Registration was rejected by admin'}), 403
        if co['is_blacklisted']:
            return jsonify({'error': 'Account has been blacklisted'}), 403

    if user['role'] == 'student':
        st = db.execute("SELECT * FROM students WHERE user_id=?", (user['id'],)).fetchone()
        if st and st['is_blacklisted']:
            return jsonify({'error': 'Account has been blacklisted'}), 403

    session['user_id']  = user['id']
    session['role']     = user['role']
    session['username'] = user['username']

    return jsonify({'message': 'Login successful', 'role': user['role'],
                    'username': user['username'], 'user_id': user['id']})


@app.route('/api/logout', methods=['POST'])
def api_logout():
    session.clear()
    return jsonify({'message': 'Logged out'})


@app.route('/api/me')
def api_me():
    if 'user_id' not in session:
        return jsonify({'authenticated': False}), 401
    return jsonify({'authenticated': True, 'user_id': session['user_id'],
                    'role': session['role'], 'username': session['username']})


# ─── REGISTER ─────────────────────────────────────────────────────────────────

@app.route('/api/register/student', methods=['POST'])
def api_register_student():
    data = request.get_json() or {}
    for f in ['username', 'password', 'name', 'email', 'phone', 'department', 'cgpa']:
        if not data.get(f):
            return jsonify({'error': f'{f} is required'}), 400
    try:
        cgpa = float(data['cgpa'])
        if not (0.0 <= cgpa <= 10.0):
            return jsonify({'error': 'CGPA must be between 0 and 10'}), 400
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid CGPA value'}), 400

    db = get_db()
    try:
        db.execute("INSERT INTO users (username,password,role) VALUES (?,?,?)",
                   (data['username'], generate_password_hash(data['password']), 'student'))
        uid = db.execute("SELECT id FROM users WHERE username=?", (data['username'],)).fetchone()['id']
        db.execute("INSERT INTO students (user_id,name,email,phone,department,cgpa,batch_year) VALUES (?,?,?,?,?,?,?)",
                   (uid, data['name'], data['email'], data['phone'],
                    data['department'], cgpa, data.get('batch_year', date.today().year)))
        db.commit()
        invalidate_cache('admin_stats')
        return jsonify({'message': 'Registered! Please log in.'})
    except sqlite3.IntegrityError:
        return jsonify({'error': 'Username already taken'}), 409


@app.route('/api/register/company', methods=['POST'])
def api_register_company():
    data = request.get_json() or {}
    for f in ['username', 'password', 'name', 'hr_contact', 'website']:
        if not data.get(f):
            return jsonify({'error': f'{f} is required'}), 400

    db = get_db()
    try:
        db.execute("INSERT INTO users (username,password,role) VALUES (?,?,?)",
                   (data['username'], generate_password_hash(data['password']), 'company'))
        uid = db.execute("SELECT id FROM users WHERE username=?", (data['username'],)).fetchone()['id']
        db.execute("INSERT INTO companies (user_id,name,hr_contact,website,description) VALUES (?,?,?,?,?)",
                   (uid, data['name'], data['hr_contact'], data['website'], data.get('description', '')))
        db.commit()
        invalidate_cache('admin_stats')
        return jsonify({'message': 'Registration submitted! Wait for admin approval.'})
    except sqlite3.IntegrityError:
        return jsonify({'error': 'Username already taken'}), 409


# ─── ADMIN ────────────────────────────────────────────────────────────────────

@app.route('/api/admin/stats')
@login_required(role='admin')
def api_admin_stats():
    cached = cache.get('admin_stats')
    if cached:
        return jsonify(cached)
    db = get_db()
    stats = {
        'students':     db.execute("SELECT COUNT(*) FROM students").fetchone()[0],
        'companies':    db.execute("SELECT COUNT(*) FROM companies").fetchone()[0],
        'drives':       db.execute("SELECT COUNT(*) FROM drives").fetchone()[0],
        'applications': db.execute("SELECT COUNT(*) FROM applications").fetchone()[0],
        'selected':     db.execute("SELECT COUNT(*) FROM applications WHERE status='Selected'").fetchone()[0],
        'approved_companies': db.execute("SELECT COUNT(*) FROM companies WHERE approval_status='approved'").fetchone()[0],
        'approved_drives':    db.execute("SELECT COUNT(*) FROM drives WHERE status='approved'").fetchone()[0],
    }
    cache.set('admin_stats', stats, timeout=300)
    return jsonify(stats)


@app.route('/api/admin/pending-companies')
@login_required(role='admin')
def api_pending_companies():
    db = get_db()
    rows = db.execute(
        "SELECT c.*,u.username FROM companies c JOIN users u ON c.user_id=u.id WHERE c.approval_status='pending'"
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/pending-drives')
@login_required(role='admin')
def api_pending_drives():
    db = get_db()
    rows = db.execute(
        "SELECT d.*,c.name as company_name FROM drives d JOIN companies c ON d.company_id=c.id WHERE d.status='pending'"
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/students')
@login_required(role='admin')
def api_admin_students():
    db = get_db()
    q  = request.args.get('q', '').strip()
    if q:
        rows = db.execute(
            "SELECT s.*,u.username FROM students s JOIN users u ON s.user_id=u.id "
            "WHERE s.name LIKE ? OR s.email LIKE ? OR s.department LIKE ?",
            (f'%{q}%', f'%{q}%', f'%{q}%')
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT s.*,u.username FROM students s JOIN users u ON s.user_id=u.id ORDER BY s.id DESC"
        ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/companies')
@login_required(role='admin')
def api_admin_companies():
    db = get_db()
    q  = request.args.get('q', '').strip()
    if q:
        rows = db.execute(
            "SELECT c.*,u.username FROM companies c JOIN users u ON c.user_id=u.id WHERE c.name LIKE ?",
            (f'%{q}%',)
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT c.*,u.username FROM companies c JOIN users u ON c.user_id=u.id ORDER BY c.id DESC"
        ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/drives')
@login_required(role='admin')
def api_admin_all_drives():
    db   = get_db()
    rows = db.execute(
        "SELECT d.*,c.name as company_name FROM drives d JOIN companies c ON d.company_id=c.id ORDER BY d.id DESC"
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/applications')
@login_required(role='admin')
def api_admin_applications():
    db   = get_db()
    rows = db.execute(
        "SELECT a.*,s.name as student_name,s.department,d.job_title,c.name as company_name "
        "FROM applications a JOIN students s ON a.student_id=s.id "
        "JOIN drives d ON a.drive_id=d.id JOIN companies c ON d.company_id=c.id ORDER BY a.id DESC"
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/admin/company/<int:cid>/<action>', methods=['POST'])
@login_required(role='admin')
def api_admin_company_action(cid, action):
    db = get_db()
    if action == 'approve':
        db.execute("UPDATE companies SET approval_status='approved' WHERE id=?", (cid,))
    elif action == 'reject':
        db.execute("UPDATE companies SET approval_status='rejected' WHERE id=?", (cid,))
    elif action == 'blacklist':
        db.execute("UPDATE companies SET is_blacklisted=1 WHERE id=?", (cid,))
        db.execute("UPDATE drives SET status='closed' WHERE company_id=?", (cid,))
        invalidate_cache('approved_drives')
    elif action == 'unblacklist':
        db.execute("UPDATE companies SET is_blacklisted=0 WHERE id=?", (cid,))
    else:
        return jsonify({'error': 'Invalid action'}), 400
    db.commit()
    invalidate_cache('admin_stats')
    return jsonify({'message': f'Company {action}d'})


@app.route('/api/admin/drive/<int:did>/<action>', methods=['POST'])
@login_required(role='admin')
def api_admin_drive_action(did, action):
    db = get_db()
    if action == 'approve':
        db.execute("UPDATE drives SET status='approved' WHERE id=?", (did,))
    elif action == 'reject':
        db.execute("UPDATE drives SET status='rejected' WHERE id=?", (did,))
    else:
        return jsonify({'error': 'Invalid action'}), 400
    db.commit()
    invalidate_cache('admin_stats', 'approved_drives')
    return jsonify({'message': f'Drive {action}d'})


@app.route('/api/admin/student/<int:sid>/<action>', methods=['POST'])
@login_required(role='admin')
def api_admin_student_action(sid, action):
    db = get_db()
    if action == 'blacklist':
        db.execute("UPDATE students SET is_blacklisted=1 WHERE id=?", (sid,))
    elif action == 'unblacklist':
        db.execute("UPDATE students SET is_blacklisted=0 WHERE id=?", (sid,))
    else:
        return jsonify({'error': 'Invalid action'}), 400
    db.commit()
    return jsonify({'message': f'Student {action}d'})


# ─── COMPANY ──────────────────────────────────────────────────────────────────

@app.route('/api/company/profile')
@login_required(role='company')
def api_company_profile():
    db = get_db()
    co = db.execute("SELECT * FROM companies WHERE user_id=?", (session['user_id'],)).fetchone()
    return jsonify(row_to_dict(co))


@app.route('/api/company/drives')
@login_required(role='company')
def api_company_drives():
    db = get_db()
    co = db.execute("SELECT id FROM companies WHERE user_id=?", (session['user_id'],)).fetchone()
    rows = db.execute(
        "SELECT d.*,COUNT(a.id) as applicant_count FROM drives d "
        "LEFT JOIN applications a ON d.id=a.drive_id WHERE d.company_id=? GROUP BY d.id ORDER BY d.id DESC",
        (co['id'],)
    ).fetchall()
    return jsonify(rows_to_list(rows))


@app.route('/api/company/drives', methods=['POST'])
@login_required(role='company')
def api_create_drive():
    db = get_db()
    co = db.execute("SELECT * FROM companies WHERE user_id=?", (session['user_id'],)).fetchone()
    if co['approval_status'] != 'approved':
        return jsonify({'error': 'Must be approved before creating drives'}), 403

    data = request.get_json() or {}
    for f in ['drive_name', 'job_title', 'job_description', 'eligibility', 'deadline']:
        if not data.get(f):
            return jsonify({'error': f'{f} is required'}), 400

    try:
        deadline = date.fromisoformat(data['deadline'])
        if deadline <= date.today():
            return jsonify({'error': 'Deadline must be a future date'}), 400
    except ValueError:
        return jsonify({'error': 'Invalid deadline format'}), 400

    db.execute(
        "INSERT INTO drives (company_id,drive_name,job_title,job_description,eligibility,"
        "min_cgpa,departments,batch_year,deadline,salary,location,interview_type) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (co['id'], data['drive_name'], data['job_title'], data['job_description'],
         data['eligibility'], float(data.get('min_cgpa', 0)),
         data.get('departments', 'ALL'), data.get('batch_year', date.today().year),
         data['deadline'], data.get('salary', ''), data.get('location', ''),
         data.get('interview_type', 'In-person'))
    )
    db.commit()
    invalidate_cache('admin_stats')
    return jsonify({'message': 'Drive submitted for admin approval'})


@app.route('/api/company/drives/<int:did>/close', methods=['POST'])
@login_required(role='company')
def api_close_drive(did):
    db = get_db()
    co = db.execute("SELECT id FROM companies WHERE user_id=?", (session['user_id'],)).fetchone()
    db.execute("UPDATE drives SET status='closed' WHERE id=? AND company_id=?", (did, co['id']))
    db.commit()
    invalidate_cache('approved_drives')
    return jsonify({'message': 'Drive closed'})


@app.route('/api/company/drives/<int:did>/applicants')
@login_required(role='company')
def api_drive_applicants(did):
    db = get_db()
    co = db.execute("SELECT id FROM companies WHERE user_id=?", (session['user_id'],)).fetchone()
    drive = db.execute("SELECT * FROM drives WHERE id=? AND company_id=?", (did, co['id'])).fetchone()
    if not drive:
        return jsonify({'error': 'Drive not found'}), 404
    apps = db.execute(
        "SELECT a.*,s.name,s.department,s.cgpa,s.email,s.phone,s.resume_path "
        "FROM applications a JOIN students s ON a.student_id=s.id WHERE a.drive_id=? ORDER BY a.id DESC",
        (did,)
    ).fetchall()
    return jsonify({'drive': row_to_dict(drive), 'applicants': rows_to_list(apps)})


@app.route('/api/company/application/<int:aid>', methods=['PATCH'])
@login_required(role='company')
def api_update_application(aid):
    data       = request.get_json() or {}
    new_status = data.get('status')
    if new_status not in ['Applied', 'Shortlisted', 'Selected', 'Rejected']:
        return jsonify({'error': 'Invalid status'}), 400
    db = get_db()
    db.execute("UPDATE applications SET status=?,remark=? WHERE id=?",
               (new_status, data.get('remark', ''), aid))
    db.commit()
    return jsonify({'message': f'Status updated to {new_status}'})


# ─── STUDENT ──────────────────────────────────────────────────────────────────

@app.route('/api/student/profile')
@login_required(role='student')
def api_student_profile():
    db = get_db()
    st = db.execute("SELECT * FROM students WHERE user_id=?", (session['user_id'],)).fetchone()
    return jsonify(row_to_dict(st))


@app.route('/api/student/profile', methods=['PATCH'])
@login_required(role='student')
def api_update_profile():
    data = request.get_json() or {}
    try:
        cgpa = float(data.get('cgpa', 0))
        if not (0.0 <= cgpa <= 10.0):
            return jsonify({'error': 'CGPA must be between 0 and 10'}), 400
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid CGPA'}), 400
    db = get_db()
    db.execute(
        "UPDATE students SET name=?,email=?,phone=?,department=?,cgpa=?,batch_year=? WHERE user_id=?",
        (data.get('name'), data.get('email'), data.get('phone'),
         data.get('department'), cgpa, data.get('batch_year'), session['user_id'])
    )
    db.commit()
    return jsonify({'message': 'Profile updated'})


@app.route('/api/student/resume', methods=['POST'])
@login_required(role='student')
def api_upload_resume():
    if 'resume' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400
    f = request.files['resume']
    if not f.filename:
        return jsonify({'error': 'No file selected'}), 400
    fname = secure_filename(f"resume_{session['user_id']}_{f.filename}")
    fpath = os.path.join(UPLOAD_FOLDER, fname)
    f.save(fpath)
    rpath = f'static/uploads/{fname}'
    db = get_db()
    db.execute("UPDATE students SET resume_path=? WHERE user_id=?", (rpath, session['user_id']))
    db.commit()
    return jsonify({'message': 'Resume uploaded', 'resume_path': rpath})


@app.route('/api/student/drives')
@login_required(role='student')
def api_student_drives():
    cached = cache.get('approved_drives')
    if not cached:
        db     = get_db()
        cached = rows_to_list(db.execute(
            "SELECT d.*,c.name as company_name FROM drives d "
            "JOIN companies c ON d.company_id=c.id "
            "WHERE d.status='approved' AND c.is_blacklisted=0 ORDER BY d.deadline ASC"
        ).fetchall())
        cache.set('approved_drives', cached, timeout=600)

    db = get_db()
    st = db.execute("SELECT id FROM students WHERE user_id=?", (session['user_id'],)).fetchone()
    applied = [r['drive_id'] for r in db.execute(
        "SELECT drive_id FROM applications WHERE student_id=?", (st['id'],)
    ).fetchall()]
    return jsonify({'drives': cached, 'applied_ids': applied})


@app.route('/api/student/drives/<int:did>')
@login_required(role='student')
def api_drive_detail(did):
    db    = get_db()
    st    = db.execute("SELECT id FROM students WHERE user_id=?", (session['user_id'],)).fetchone()
    drive = db.execute(
        "SELECT d.*,c.name as company_name FROM drives d JOIN companies c ON d.company_id=c.id WHERE d.id=?",
        (did,)
    ).fetchone()
    if not drive:
        return jsonify({'error': 'Drive not found'}), 404
    applied = db.execute(
        "SELECT 1 FROM applications WHERE student_id=? AND drive_id=?", (st['id'], did)
    ).fetchone() is not None
    return jsonify({'drive': row_to_dict(drive), 'already_applied': applied})


@app.route('/api/student/apply/<int:did>', methods=['POST'])
@login_required(role='student')
def api_apply_drive(did):
    db    = get_db()
    st    = db.execute("SELECT * FROM students WHERE user_id=?", (session['user_id'],)).fetchone()
    drive = db.execute("SELECT * FROM drives WHERE id=? AND status='approved'", (did,)).fetchone()
    if not drive:
        return jsonify({'error': 'Drive not available'}), 400
    # Eligibility check
    if st['cgpa'] < (drive['min_cgpa'] or 0):
        return jsonify({'error': f"Minimum CGPA required is {drive['min_cgpa']}"}), 403
    try:
        db.execute(
            "INSERT INTO applications (student_id,drive_id,applied_date,status) VALUES (?,?,?,?)",
            (st['id'], did, str(date.today()), 'Applied')
        )
        db.commit()
        invalidate_cache('admin_stats')
        return jsonify({'message': 'Application submitted!'})
    except sqlite3.IntegrityError:
        return jsonify({'error': 'Already applied for this drive'}), 409


@app.route('/api/student/applications')
@login_required(role='student')
def api_student_applications():
    db = get_db()
    st = db.execute("SELECT id FROM students WHERE user_id=?", (session['user_id'],)).fetchone()
    rows = db.execute(
        "SELECT a.*,d.job_title,d.drive_name,d.deadline,c.name as company_name "
        "FROM applications a JOIN drives d ON a.drive_id=d.id "
        "JOIN companies c ON d.company_id=c.id WHERE a.student_id=? ORDER BY a.applied_date DESC",
        (st['id'],)
    ).fetchall()
    return jsonify(rows_to_list(rows))


# ─── ASYNC JOBS ───────────────────────────────────────────────────────────────

@app.route('/api/student/export-csv', methods=['POST'])
@login_required(role='student')
def api_export_csv():
    try:
        from tasks import export_applications_csv
        task = export_applications_csv.delay(session['user_id'])
        return jsonify({'message': 'Export started! Check your email shortly.', 'task_id': task.id})
    except Exception as e:
        return jsonify({'error': f'Could not start export: {e}'}), 500


@app.route('/api/student/export-status/<task_id>')
@login_required(role='student')
def api_export_status(task_id):
    try:
        from celery_app import celery
        result = celery.AsyncResult(task_id)
        return jsonify({'state': result.state, 'result': result.result if result.ready() else None})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ─── STATIC UPLOADS ───────────────────────────────────────────────────────────

@app.route('/static/uploads/<path:fname>')
def serve_upload(fname):
    return send_from_directory(UPLOAD_FOLDER, fname)


# ─── MAIN ─────────────────────────────────────────────────────────────────────

if __name__ == '__main__':
    init_db()
    app.run(debug=True)
