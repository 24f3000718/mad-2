# Placement Portal — Day 1 Setup

## Folder structure after Day 1
```
placement_portal/
├── app.py              ← Flask JSON API (all routes)
├── placement.db        ← SQLite DB (auto-created on first run)
├── static/
│   ├── index.html      ← Vue 3 SPA (entire frontend)
│   └── uploads/        ← student resumes saved here
└── README.md
```

## Run instructions

```bash
# 1. Install dependencies
pip install flask werkzeug

# 2. Start the server (DB + admin auto-created on first boot)
python app.py
```

Then open: http://127.0.0.1:5000

## Default admin credentials
- Username: `admin`
- Password: `admin123`

## What's working on Day 1
- Flask is now a pure JSON API (no Jinja2 HTML rendering)
- Vue 3 SPA loads at `/` and handles all navigation
- Login / Logout with Flask session
- Session persistence — refreshing page keeps you logged in via `/api/me`
- Role-based navbar (admin / company / student auto-detected)
- Student registration + company registration
- Admin dashboard — stats, pending company/drive approvals, blacklist
- Company dashboard — drive list, create drive, view applicants, update status
- Student dashboard — browse drives, apply, view application history, edit profile

## Day 2 plan
Add Redis caching + Celery background jobs setup
