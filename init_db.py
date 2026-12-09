"""Create the database and the first admin (no default password exists).
   python init_db.py          -> create admin
   python init_db.py reset    -> change an admin password"""
import sys, getpass, sqlite3
from werkzeug.security import generate_password_hash
import app as A
A.init_db()
c = sqlite3.connect(A.DB)
def ask_pw():
    while True:
        p = getpass.getpass('Password (min 10 chars): ')
        if len(p) >= 10 and p == getpass.getpass('Repeat password: '):
            return generate_password_hash(p)
        print('Too short or not matching, try again.')
if len(sys.argv) > 1 and sys.argv[1] == 'reset':
    eid = input('Admin ID: ').strip().upper()
    n = c.execute("UPDATE users SET pw_hash=?, active=1 WHERE emp_id=? AND role='admin'", (ask_pw(), eid)).rowcount
    c.commit(); print('Password changed.' if n else 'No such admin.')
else:
    eid = (input('Admin ID [ADMIN-001]: ').strip() or 'ADMIN-001').upper()
    name = input('Admin name: ').strip() or 'Admin'
    try:
        c.execute("INSERT INTO users(emp_id,name,role,pw_hash) VALUES(?,?,'admin',?)", (eid, name, ask_pw()))
        c.commit(); print('Admin created. Login at /admin/login')
    except sqlite3.IntegrityError:
        print('That ID already exists.')
