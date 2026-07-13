# PlacePro — GNITS Placement Portal
### MAD1 Project | Flask + Vue 3 + Redis + Celery

---

## Folder Structure
```
placepro/
├── app.py              ← Flask JSON API (all routes)
├── celery_app.py       ← Celery + Redis config
├── tasks.py            ← Background jobs (CSV export, reminders, report)
├── requirements.txt    ← Python dependencies
├── placement.db        ← SQLite DB (auto-created on first run)
├── static/
│   ├── index.html      ← Vue 3 SPA (entire frontend)
│   └── uploads/        ← Student resumes saved here
└── templates/          ← Not used (kept for structure)
```

---

## Setup & Run

### Step 1 — Install dependencies
```bash
pip install -r requirements.txt
```

### Step 2 — Start Flask
```bash
python app.py
```
Open: **http://127.0.0.1:5000**

Admin is created automatically on first run.

---

## Default Credentials
| Role    | Username | Password  |
|---------|----------|-----------|
| Admin   | admin    | admin123  |

---

## Running Background Jobs (Optional — needs Redis)

Make sure Redis is running:
```bash
# Windows: download Redis from https://redis.io/download
# Mac:     brew install redis && redis-server
# Linux:   sudo apt install redis && redis-server
redis-server
```

Then in separate terminals:
```bash
# Terminal 2 — Celery worker (processes jobs)
celery -A celery_app worker --loglevel=info

# Terminal 3 — Celery beat (runs scheduled jobs)
celery -A celery_app beat --loglevel=info
```

---

## Email Setup (for reminders + CSV export)

Set these environment variables before running:

**Windows (Command Prompt):**
```
set PP_EMAIL=your_gmail@gmail.com
set PP_EMAIL_PASS=your_app_password_here
set PP_ADMIN_EMAIL=admin_receiver@gmail.com
python app.py
```

**Mac/Linux:**
```bash
export PP_EMAIL=your_gmail@gmail.com
export PP_EMAIL_PASS=your_app_password_here
export PP_ADMIN_EMAIL=admin_receiver@gmail.com
python app.py
```

> **How to get Gmail App Password:**
> Google Account → Security → 2-Step Verification → App passwords → Generate

---

## Features Implemented

### Core (Days 1–6)
- [x] Flask pure JSON API — no Jinja2 HTML rendering
- [x] Vue 3 SPA via CDN — single `index.html`, no build step
- [x] Session-based auth with role detection (admin / company / student)
- [x] Session persistence — page refresh keeps you logged in
- [x] Role-based navbar
- [x] Student registration + company registration
- [x] Admin dashboard — stats cards, pending approvals, blacklist management
- [x] Company dashboard — create drives, view applicants, update status
- [x] Student dashboard — browse drives, apply, view history, edit profile
- [x] Redis caching — admin stats (5 min), approved drives (10 min)
- [x] Cache invalidation on mutations
- [x] Backend validation — CGPA range, future deadline, eligibility check
- [x] Duplicate application prevention (DB UNIQUE constraint)
- [x] Resume upload (PDF/DOC)
- [x] Search — companies and students

### Background Jobs (Days 7–8)
- [x] CSV export — async Celery task, emails CSV to student
- [x] Daily deadline reminders — emails students about drives closing in 3 days
- [x] Monthly HTML report — emails admin with placement statistics

### UI & Polish (Days 9–10)
- [x] Chart.js — bar chart (application statuses), doughnut chart (drive overview)
- [x] Bootstrap 5 — responsive layout, mobile-friendly
- [x] Drive cards with "CLOSING SOON" badge
- [x] Search + filter + sort on student drive list
- [x] Frontend form validation (HTML5 — required, pattern, min/max)
- [x] Loading spinners on all async operations
- [x] Flash notifications for all actions

---

## API Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | /api/login | Login (all roles) |
| POST | /api/logout | Logout |
| GET  | /api/me | Check current session |
| POST | /api/register/student | Student registration |
| POST | /api/register/company | Company registration |
| GET  | /api/admin/stats | Dashboard stats (cached) |
| GET  | /api/admin/pending-companies | Companies awaiting approval |
| GET  | /api/admin/pending-drives | Drives awaiting approval |
| GET  | /api/admin/students | All students (searchable) |
| GET  | /api/admin/companies | All companies (searchable) |
| GET  | /api/admin/drives | All drives |
| GET  | /api/admin/applications | All applications |
| POST | /api/admin/company/\<id\>/\<action\> | approve/reject/blacklist |
| POST | /api/admin/drive/\<id\>/\<action\> | approve/reject |
| POST | /api/admin/student/\<id\>/\<action\> | blacklist/unblacklist |
| GET  | /api/company/profile | Company profile |
| GET  | /api/company/drives | Company's drives |
| POST | /api/company/drives | Create new drive |
| POST | /api/company/drives/\<id\>/close | Close a drive |
| GET  | /api/company/drives/\<id\>/applicants | Applicants for a drive |
| PATCH| /api/company/application/\<id\> | Update application status |
| GET  | /api/student/profile | Student profile |
| PATCH| /api/student/profile | Update profile |
| POST | /api/student/resume | Upload resume |
| GET  | /api/student/drives | All approved drives (cached) |
| GET  | /api/student/drives/\<id\> | Drive detail |
| POST | /api/student/apply/\<id\> | Apply for a drive |
| GET  | /api/student/applications | Student's application history |
| POST | /api/student/export-csv | Trigger CSV export job |
| GET  | /api/student/export-status/\<task_id\> | Poll export status |

---

## ER Diagram (Tables)

```
users ──────────────────────────────────────────────────
  id, username, password, role, is_active

students (user_id FK → users.id) ──────────────────────
  id, user_id, name, email, phone, department,
  cgpa, batch_year, resume_path, is_blacklisted

companies (user_id FK → users.id) ─────────────────────
  id, user_id, name, hr_contact, website, description,
  approval_status, is_blacklisted

drives (company_id FK → companies.id) ─────────────────
  id, company_id, drive_name, job_title, job_description,
  eligibility, min_cgpa, departments, batch_year,
  deadline, salary, location, interview_type, status, created_at

applications (student_id FK → students.id, drive_id FK → drives.id)
  id, student_id, drive_id, applied_date, status, remark
  UNIQUE(student_id, drive_id)
```
