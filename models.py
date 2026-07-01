import sqlite3

def init():
    conn = sqlite3.connect('placement.db')
    c = conn.cursor()
    q = '''CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password TEXT NOT NULL ,
        role TEXT NOT NULL ,
        is_active INTEGER DEFAULT 1)'''
    c.execute(q)

    q1 = '''CREATE TABLE IF NOT EXISTS students (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE,
        name TEXT, 
        email TEXT, 
        phone TEXT,
        department TEXT, 
        cgpa REAL,
        resume_path TEXT,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )'''
    c.execute(q1)

    q2 = '''CREATE TABLE IF NOT EXISTS companies (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER UNIQUE,
        name TEXT, 
        hr_contact TEXT,
        website TEXT,
        approval_status TEXT DEFAULT 'pending',  -- pending/approved/rejected
        is_blacklisted INTEGER DEFAULT 0,
        FOREIGN KEY(user_id) REFERENCES users(id)
    )'''
    c.execute(q2)

    q3 = '''CREATE TABLE IF NOT EXISTS drives (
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
    )'''
    c.execute(q3)

    q4 = '''CREATE TABLE IF NOT EXISTS applications (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        student_id INTEGER NOT NULL,
        drive_id INTEGER NOT NULL,
        applied_date TEXT,
        status TEXT DEFAULT 'Applied',
        remark TEXT,
        UNIQUE(student_id, drive_id),
        FOREIGN KEY(student_id) REFERENCES students(id),
        FOREIGN KEY(drive_id) REFERENCES drives(id)
    )'''
    c.execute(q4)

    conn.commit()
    conn.close()


if __name__ == '__main__':
    init()
