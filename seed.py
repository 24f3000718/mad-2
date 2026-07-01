import sqlite3
from werkzeug.security import generate_password_hash

def seed():
    conn = sqlite3.connect('placement.db')
    c = conn.cursor()

    c.execute('''INSERT OR IGNORE INTO USERS (username , password , role ) VALUES (?,?,?)''',
              ('admin' , generate_password_hash('admin123'),'admin'))
    conn.commit()
    conn.close()
    print("Admin Created")

if __name__ == '__main__':
    seed()