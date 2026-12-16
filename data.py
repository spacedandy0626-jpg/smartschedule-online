"""Master data schema, demo fixtures and audit helpers."""
import json
import os
import database
from datetime import datetime, timezone

DEFAULTS={'comfortable_day':4,'comfortable_run':3,'period_minutes':90,'group_window_limit':1,'lecture_limit':3,'weight_group_gap':10,'weight_teacher_gap':5,'weight_fatigue':8,'weight_preference':5,'weight_balance':3,'weight_lecture':4}
def initial_password(role):
    if not database.ONLINE:
        return role + "123"
    policy = {"admin":"SMART_ADMIN_PASSWORD", "manager":"SMART_MANAGER_PASSWORD", "student":"SMART_VIEWER_PASSWORD", "teacher":"SMART_VIEWER_PASSWORD"}
    password = os.getenv(policy[role], "")
    if len(password) < 12:
        raise RuntimeError(policy[role] + " must be at least 12 characters")
    return password

def setup(c,groups,hpw):
    c.executescript("""
    CREATE TABLE IF NOT EXISTS teachers(name TEXT PRIMARY KEY,max_day INTEGER NOT NULL CHECK(max_day BETWEEN 1 AND 6),max_week INTEGER NOT NULL CHECK(max_week BETWEEN 1 AND 30));
    CREATE TABLE IF NOT EXISTS rooms(name TEXT PRIMARY KEY,capacity INTEGER NOT NULL CHECK(capacity>0),kind TEXT NOT NULL CHECK(kind IN ('lecture','lab','seminar')));
    CREATE TABLE IF NOT EXISTS student_groups(name TEXT PRIMARY KEY,size INTEGER NOT NULL CHECK(size>0));
    CREATE TABLE IF NOT EXISTS subjects(name TEXT PRIMARY KEY,kind TEXT NOT NULL CHECK(kind IN ('lecture','lab','seminar')),credits INTEGER NOT NULL CHECK(credits BETWEEN 1 AND 12));
    CREATE TABLE IF NOT EXISTS availability(teacher TEXT REFERENCES teachers(name) ON DELETE CASCADE,day INTEGER CHECK(day BETWEEN 1 AND 5),period INTEGER CHECK(period BETWEEN 1 AND 6),state TEXT CHECK(state IN ('preferred','unavailable')),PRIMARY KEY(teacher,day,period));
    CREATE TABLE IF NOT EXISTS curriculum(id INTEGER PRIMARY KEY,subject TEXT REFERENCES subjects(name),grp TEXT REFERENCES student_groups(name),teacher TEXT REFERENCES teachers(name),periods INTEGER CHECK(periods BETWEEN 1 AND 30),UNIQUE(subject,grp,teacher));
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY,scope TEXT NOT NULL,target TEXT NOT NULL,message TEXT NOT NULL,created_at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS notification_reads(user_id INTEGER REFERENCES users(id),notification_id INTEGER REFERENCES notifications(id) ON DELETE CASCADE,PRIMARY KEY(user_id,notification_id));
    CREATE TABLE IF NOT EXISTS audit_logs(id INTEGER PRIMARY KEY,user_id INTEGER,action TEXT,detail TEXT,created_at TEXT);
    """)
    for col in ['teacher_name','group_name']:
        if col not in database.column_names(c,'users'):
            c.execute(f'ALTER TABLE users ADD COLUMN {col} TEXT')
    for k,v in DEFAULTS.items():database.ignore_insert(c,'INSERT INTO settings VALUES(?,?)',(k,v))
    if not c.execute('SELECT 1 FROM student_groups').fetchone():
        c.executemany('INSERT INTO student_groups VALUES(?,?)',[(g,25) for g in groups])
        # Demo data, not a real school roster.
        teacher_rows = [('Б.Ганбат',6,24),('Д.Оюун',6,24),('Э.Билгүүн',6,24),('Н.Саруул',6,24),('Ц.Номин',6,24),('С.Тунгалаг',6,24)]+[(f'Жишээ багш {i:02}',6,24) for i in range(1,15)]
        c.executemany('INSERT INTO teachers VALUES(?,?,?)',teacher_rows)
        room_rows = [('Лаб-1',30,'lab'),('Лаб-2',30,'lab'),('201',35,'lecture'),('105',35,'lecture'),('204',35,'lecture'),('110',35,'lecture')]+[(f'Жишээ {i:02}',35,'lecture') for i in range(1,9)]+[(f'Жишээ лаб {i}',30,'lab') for i in range(1,5)]
        c.executemany('INSERT INTO rooms VALUES(?,?,?)',room_rows)
        subs=[('Объект хандлагат програмчлал','lab',3),('Өгөгдлийн сан','lab',3),('Физик','lecture',3),('Математик','lecture',3),('Уран зохиол','lecture',2),('Англи хэл','lecture',2)]
        c.executemany('INSERT INTO subjects VALUES(?,?,?)',subs)
        ts=[r['name'] for r in c.execute('SELECT * FROM teachers ORDER BY name')]
        curriculum_rows=[]
        for i,g in enumerate(groups):
            for j,(s,_,_) in enumerate(subs):
                curriculum_rows.append((s,g,ts[(i*3+j)%len(ts)],2))
        c.executemany('INSERT INTO curriculum(subject,grp,teacher,periods) VALUES(?,?,?,?)',curriculum_rows)
    c.execute("UPDATE users SET group_name='1-1' WHERE role='student' AND group_name IS NULL")
    if not c.execute("SELECT 1 FROM users WHERE username='teacher'").fetchone():
        c.execute("INSERT INTO users(username,pw,name,role,teacher_name) VALUES(?,?,?,?,?)",('teacher',hpw(initial_password('teacher')),'Б.Ганбат','teacher','Б.Ганбат'))

def now():return datetime.now(timezone.utc).isoformat(timespec='seconds')
def audit(c,u,action,detail):
    c.execute('INSERT INTO audit_logs(user_id,action,detail,created_at) VALUES(?,?,?,?)',(u['id'],action,json.dumps(detail,ensure_ascii=False),now()))
def notice(c,entries,message):
    for scope,key in [('teacher','teacher'),('student','group')]:
        for target in {e[key] for e in entries}:
            c.execute('INSERT INTO notifications(scope,target,message,created_at) VALUES(?,?,?,?)',(scope,target,message,now()))
