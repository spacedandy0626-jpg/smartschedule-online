"""Master-data, settings, notifications, backup, and version endpoints."""
import io, sqlite3, tempfile, os
from contextlib import closing
from fastapi import Depends, HTTPException, Body
from fastapi.responses import StreamingResponse
import data, engine, database
import json

TABLES={'teachers':('teachers',['name','max_day','max_week']),'rooms':('rooms',['name','capacity','kind']),'groups':('student_groups',['name','size']),'subjects':('subjects',['name','kind','credits']),'curriculum':('curriculum',['subject','grp','teacher','periods']),'availability':('availability',['teacher','day','period','state'])}
def register(app,conn,auth,manager,hpw,full,db):
    def admin(u=Depends(auth)):
        if u['role']!='admin':raise HTTPException(403,'Зөвхөн админ')
        return u
    def spec(kind):
        if kind not in TABLES:raise HTTPException(404,'Бүртгэл олдсонгүй')
        return TABLES[kind]
    @app.get('/api/master')
    def masterdata(u=Depends(manager)):
        with conn() as c:
            return {**{k:[dict(x) for x in c.execute(f'SELECT * FROM {t}')] for k,(t,_) in TABLES.items()},'settings':engine.context(c)['settings']}
    def validate(kind,row,fields):
        if set(row)!=set(fields):raise HTTPException(422,'Бүх талбарыг зөв бөглөнө үү')
        nums={'max_day':(1,6),'max_week':(1,30),'capacity':(1,1000),'size':(1,1000),'credits':(1,12),'periods':(1,30),'day':(1,5),'period':(1,6)}
        for k,v in row.items():
            if k in nums:
                a,b=nums[k]
                if type(v)!=int or not a<=v<=b:raise HTTPException(422,f'{k}: {a}–{b} утга шаардлагатай')
            elif not isinstance(v,str) or not v.strip() or len(v)>120:raise HTTPException(422,f'{k}: буруу утга')
        if 'kind' in row and row['kind'] not in ('lecture','lab','seminar'):raise HTTPException(422,'Төрөл буруу')
        if 'state' in row and row['state'] not in ('preferred','unavailable'):raise HTTPException(422,'Төлөв буруу')
    @app.post('/api/master/{kind}')
    def save(kind:str,row:dict=Body(...),u=Depends(manager)):
        table,fields=spec(kind);validate(kind,row,fields)
        keys={'availability':['teacher','day','period'],'curriculum':['subject','grp','teacher']}.get(kind,['name'])
        if kind=='groups' and row['name'] not in [f'{i}-{j}' for i in range(1,6) for j in range(1,5 if i!=5 else 4)]:raise HTTPException(422,'19 ангийн нэгийг сонгоно уу')
        update=[k for k in fields if k not in keys]
        sql=f"INSERT INTO {table} ({','.join(fields)}) VALUES ({','.join('?' for _ in fields)}) ON CONFLICT({','.join(keys)}) DO UPDATE SET "+','.join(f'{k}=excluded.{k}' for k in update)
        try:
            with conn() as c:
                c.execute(sql,[row[k] for k in fields])
                data.audit(c,u,'master_upsert',{'kind':kind,'row':row})
        except database.INTEGRITY_ERRORS:raise HTTPException(409,'Холбоотой бүртгэл эсвэл утга буруу')
        return {'ok':True}
    @app.delete('/api/master/{kind}')
    def delete(kind:str,row:dict=Body(...),u=Depends(manager)):
        table,_=spec(kind);keys={'availability':['teacher','day','period'],'curriculum':['subject','grp','teacher']}.get(kind,['name'])
        if set(row)!=set(keys):raise HTTPException(422,'Түлхүүр буруу')
        try:
            with conn() as c:
                if kind in ('teachers','rooms','groups','subjects'):
                    f={'teachers':'teacher','rooms':'room','groups':'grp','subjects':'subject'}[kind]
                    if c.execute(f'SELECT 1 FROM entries WHERE {f}=?',(row['name'],)).fetchone():raise HTTPException(409,'Хуваарьт ашиглагдаж байгаа бүртгэлийг устгахгүй')
                if kind in ('teachers','groups'):
                    col='teacher_name' if kind=='teachers' else 'group_name'
                    if c.execute(f'SELECT 1 FROM users WHERE {col}=?',(row['name'],)).fetchone():raise HTTPException(409,'Хэрэглэгчтэй холбоотой')
                c.execute(f'DELETE FROM {table} WHERE '+' AND '.join(f'{k}=?' for k in keys),[row[k] for k in keys])
                data.audit(c,u,'master_delete',{'kind':kind,'row':row})
        except database.INTEGRITY_ERRORS:raise HTTPException(409,'Холбоотой бүртгэл байгаа тул устгахгүй')
        return {'ok':True}
    @app.put('/api/settings')
    def settings(row:dict=Body(...),u=Depends(manager)):
        bounds={'comfortable_day':(1,6),'comfortable_run':(1,6),'period_minutes':(1,180),'group_window_limit':(0,5),'lecture_limit':(1,6)}
        for k,v in row.items():
            if k not in data.DEFAULTS or type(v)!=int:raise HTTPException(422,'Тохиргоо буруу')
            a,b=bounds.get(k,(0,100))
            if not a<=v<=b:raise HTTPException(422,f'{k}: {a}–{b}')
        with conn() as c:
            for k,v in row.items():c.execute('UPDATE settings SET value=? WHERE key=?',(v,k))
            data.audit(c,u,'settings',row)
        return {'ok':True}
    @app.post('/api/schedules/new')
    def new(row:dict=Body(...),u=Depends(manager)):
        name=str(row.get('name','')).strip()
        if not name or len(name)>120:raise HTTPException(422,'Нэр буруу')
        with conn() as c:
            sid=database.insert_id(c,"INSERT INTO schedules(name,status) VALUES(?,'draft')",(name,))
            data.audit(c,u,'new',{'id':sid})
        return {'id':sid}
    @app.post('/api/schedules/{sid}/restore')
    def restore(sid:int,row:dict=Body(default={}),u=Depends(manager)):
        with conn() as c:
            old=full(c,sid)
            name=str(row.get('name') or old['schedule']['name']+' (хуулбар)')[:120]
            n=database.insert_id(c,"INSERT INTO schedules(name,status) VALUES(?,'draft')",(name,))
            c.execute('INSERT INTO entries(schedule_id,subject,grp,teacher,room,day,period,is_locked) SELECT ?,subject,grp,teacher,room,day,period,is_locked FROM entries WHERE schedule_id=?',(n,sid))
            data.audit(c,u,'restore',{'from':sid,'to':n})
        return {'id':n}
    @app.get('/api/notifications')
    def notifications(u=Depends(auth)):
        with conn() as c:
            return [dict(r) for r in c.execute('''SELECT n.*,CASE WHEN r.user_id IS NULL THEN 0 ELSE 1 END AS seen FROM notifications n LEFT JOIN notification_reads r ON r.notification_id=n.id AND r.user_id=? WHERE n.scope=? AND n.target=? ORDER BY n.id DESC LIMIT 100''',(u['id'],u['role'],u['teacher_name'] if u['role']=='teacher' else u['group_name']))]
    @app.post('/api/notifications/{nid}/read')
    def read(nid:int,u=Depends(auth)):
        with conn() as c:
            target=u['teacher_name'] if u['role']=='teacher' else u['group_name']
            if not c.execute('SELECT 1 FROM notifications WHERE id=? AND scope=? AND target=?',(nid,u['role'],target)).fetchone():raise HTTPException(404,'Мэдэгдэл олдсонгүй')
            database.ignore_insert(c,'INSERT INTO notification_reads VALUES(?,?)',(u['id'],nid))
        return {'ok':True}
    @app.get('/api/users')
    def users(u=Depends(admin)):
        with conn() as c:return [dict(x) for x in c.execute('SELECT id,username,name,role,teacher_name,group_name FROM users')]
    @app.post('/api/users')
    def add_user(row:dict=Body(...),u=Depends(admin)):
        username=str(row.get('username','')).strip();pw=str(row.get('password',''));name=str(row.get('name','')).strip();role=row.get('role')
        if not username or not name or len(pw)<8 or role not in ('teacher','student','manager','admin'):raise HTTPException(422,'Нэр, 8-аас дээш тэмдэгттэй нууц үг, эрх шаардлагатай')
        tn=row.get('teacher_name') if role=='teacher' else None;gn=row.get('group_name') if role=='student' else None
        try:
            with conn() as c:
                if role=='teacher' and not c.execute('SELECT 1 FROM teachers WHERE name=?',(tn,)).fetchone():raise HTTPException(422,'Багш сонгоно уу')
                if role=='student' and not c.execute('SELECT 1 FROM student_groups WHERE name=?',(gn,)).fetchone():raise HTTPException(422,'Анги сонгоно уу')
                c.execute('INSERT INTO users(username,pw,name,role,teacher_name,group_name) VALUES(?,?,?,?,?,?)',(username,hpw(pw),name,role,tn,gn))
                data.audit(c,u,'create_user',{'username':username,'role':role})
        except database.INTEGRITY_ERRORS:raise HTTPException(409,'Нэвтрэх нэр давхцаж байна')
        return {'ok':True}
    @app.get('/api/audit')
    def audit(u=Depends(admin)):
        with conn() as c:return [dict(x) for x in c.execute('SELECT * FROM audit_logs ORDER BY id DESC LIMIT 200')]
    @app.get('/api/backup')
    def backup(u=Depends(admin)):
        if database.ONLINE:
            tables = ["users","schedules","entries","teachers","rooms","student_groups","subjects","availability","curriculum","settings","notifications","notification_reads","audit_logs"]
            with conn() as c:
                snapshot = {table:[dict(row) for row in c.execute("SELECT * FROM "+table)] for table in tables}
                data.audit(c,u,"backup",{})
            payload=json.dumps(snapshot,ensure_ascii=False).encode()
            return StreamingResponse(io.BytesIO(payload),media_type="application/json",headers={"Content-Disposition":'attachment; filename="smartschedule_backup.json"'})
        fd,path=tempfile.mkstemp(suffix='.db');os.close(fd)
        try:
            with closing(sqlite3.connect(db)) as source, closing(sqlite3.connect(path)) as dst:
                source.backup(dst)
            with open(path,'rb') as backup_file:
                payload=backup_file.read()
        finally:os.unlink(path)
        with conn() as c:data.audit(c,u,'backup',{})
        return StreamingResponse(io.BytesIO(payload),media_type='application/octet-stream',headers={'Content-Disposition':'attachment; filename="smartschedule_backup.db"'})
