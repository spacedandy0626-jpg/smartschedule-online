"""Run python test_system.py. Uses a new temporary database, never real data."""
import os,tempfile,time,json,io,sqlite3
from pathlib import Path
from collections import Counter
from openpyxl import Workbook
with tempfile.TemporaryDirectory() as tmp:
    os.environ['SMART_DB']=str(Path(tmp)/'test.db');os.environ['SMART_SECRET']=str(Path(tmp)/'.secret')
    from fastapi.testclient import TestClient
    import main,engine
    c=TestClient(main.app);results=[]
    def record(id,name,expect,actual,ok):
        results.append(dict(id=id,name=name,expected=str(expect),actual=str(actual),passed=bool(ok)))
        print(id,'PASS' if ok else 'FAIL',name,actual)
    def check(id,name,r,expected=200):
        record(id,name,expected,r.status_code,r.status_code==expected)
        if r.status_code!=expected:print(r.text[:400])
        return r
    def login(name,pw):return {'Authorization':'Bearer '+c.post('/api/auth/login',json={'username':name,'password':pw}).json()['token']}
    h=login('manager','manager123');a=login('admin','admin123');t=login('teacher','teacher123');u=login('student','student123')
    check('TC-16a','Буруу нууц үг',c.post('/api/auth/login',json={'username':'manager','password':'wrong'}),401)
    check('TC-16b','Нэвтрээгүй хүсэлт',c.get('/api/schedules'),401)
    check('TC-16c','Оюутан засах эрхгүй',c.post('/api/schedules/new',headers=u,json={'name':'test'}),403)
    master=c.get('/api/master',headers=h).json();record('A-01','19 анги ба 30 цагийн нүд','19/30',f"{len(master['groups'])}/{len(c.get('/api/time-slots',headers=h).json())}",len(master['groups'])==19 and len(c.get('/api/time-slots',headers=h).json())==30)
    for kind,row in [('teachers',{'name':'Тест багш','max_day':5,'max_week':20}),('rooms',{'name':'Тест өрөө','capacity':30,'kind':'lecture'}),('subjects',{'name':'Тест хичээл','kind':'lecture','credits':2}),('groups',{'name':'1-1','size':25})]:
        check('TC-04' if kind=='rooms' else 'A-02',kind+' бүртгэх',c.post('/api/master/'+kind,headers=h,json=row))
    check('TC-03','Багшийн боломжгүй цаг',c.post('/api/master/availability',headers=h,json={'teacher':'Тест багш','day':1,'period':2,'state':'unavailable'}))
    check('A-03','Сургалтын төлөвлөгөө нэмэх',c.post('/api/master/curriculum',headers=h,json={'subject':'Тест хичээл','grp':'1-1','teacher':'Тест багш','periods':1}))
    sid=c.post('/api/schedules/new',headers=h,json={'name':'Тест ноорог'}).json()['id'];p=f'/api/schedules/{sid}'
    base={'subject':'Тест хичээл','group':'1-1','teacher':'Тест багш','room':'Тест өрөө','day':1,'period':1}
    r=check('TC-01','Хичээл бүртгэх',c.post(p+'/entries',headers=h,json=base));eid=r.json()['entries'][0]['id'];ep=p+'/entries/'+str(eid)
    for k,over in [('TC-05',{'group':'1-2','room':'105'}),('TC-06',{'teacher':'Б.Ганбат','group':'1-2'}),('TC-07',{'teacher':'Б.Ганбат','room':'105'})]:
        check(k,'Давхцал хориглох',c.post(p+'/entries',headers=h,json=base|over),409)
    check('TC-09','Боломжгүй цаг',c.put(ep,headers=h,json={'period':2}),409)
    check('TC-08','Жижиг танхим бүртгэх',c.post('/api/master/rooms',headers=h,json={'name':'Жижиг','capacity':10,'kind':'lecture'}))
    check('TC-08','Багтаамж шалгах',c.put(ep,headers=h,json={'room':'Жижиг'}),409)
    check('A-04','Танхимын төрөл шалгах',c.put(ep,headers=h,json={'room':'Лаб-1'}),409)
    r=check('TC-10','Урьдчилсан шалгалт',c.post(ep+'/check',headers=h,json={'period':2}));record('TC-10','Шалтгаан','TEACHER_UNAVAILABLE',r.json()['violations'],not r.json()['ok'])
    check('TC-02','Хичээл засах',c.put(ep,headers=h,json={'period':3}))
    r=c.post(p+'/entries',headers=h,json=base|{'day':2});other=r.json()['entries'][-1]['id'];check('TC-02','Хичээл устгах',c.delete(p+'/entries/'+str(other),headers=h))
    check('A-05','Түгжих',c.put(ep+'/lock',headers=h,json={'locked':True}))
    check('A-06','Түгжсэн хичээл засах',c.put(ep,headers=h,json={'period':4}),409)
    check('A-07','Түгжсэн хичээл устгах',c.delete(ep,headers=h),409)
    r=check('TC-12','19 ангийн автомат хуваарь',c.post('/api/schedules/generate',headers=h,json={'source':'curriculum','keep_locked_from':sid,'time_limit':5,'name':'19 анги'}))
    solver_seconds=r.json()['solver']['seconds'];gen=r.json()['schedule']['id'];g=f'/api/schedules/{gen}';q=c.get(g,headers=h).json()
    expected=sum(x['periods'] for x in c.get('/api/master',headers=h).json()['curriculum'])
    record('TC-12','Бүх пар байршуулсан, 0 зөрчил',f'{expected}/0',f"{len(q['entries'])}/{len(q['conflicts'])}",len(q['entries'])==expected and not q['conflicts'])
    record('A-08','Түгжээ хадгалсан',True,any(x['is_locked'] and x['period']==3 and x['subject']==base['subject'] for x in q['entries']),any(x['is_locked'] and x['period']==3 and x['subject']==base['subject'] for x in q['entries']))
    ctx=engine.context(sqlite3.connect(main.DB)) if False else None
    with main.conn() as db:ctx=engine.context(db)
    sample=[base|{'day':1,'period':p} for p in [1,2,3,4,6]]
    m=engine.metrics(sample,ctx)['teachers'][0];record('TC-11','Багшийн пар, дараалал, цонх, ядралт','5/4/1/2',f"{m['weekly']}/{m['longest']}/{m['windows']}/{m['fatigue']}",(m['weekly'],m['longest'],m['windows'],m['fatigue'])==(5,4,1,2))
    check('TC-16','Оюутан ноорог харахгүй',c.get(g,headers=u),404)
    check('TC-14','Нийтлэх',c.post(g+'/publish',headers=h))
    for role,head,key,val in [('teacher',t,'teacher','Б.Ганбат'),('student',u,'group','1-1')]:
        r=check('TC-13',role+' хуваарь харах',c.get(g,headers=head));es=r.json()['entries'];record('TC-16',role+' зөвхөн өөрийн хуваарь',True,bool(es) and all(x[key]==val for x in es),bool(es) and all(x[key]==val for x in es))
        r=c.get('/api/notifications',headers=head);record('TC-14',role+' мэдэгдэл',True,bool(r.json()),bool(r.json()))
        if r.json():check('A-09','Мэдэгдэл унших',c.post('/api/notifications/'+str(r.json()[0]['id'])+'/read',headers=head))
    check('A-10','Нийтэлсэн хуваарь өөрчлөх хориг',c.post(g+'/entries',headers=h,json=base),409)
    r=check('TC-15','Өмнөх хувилбар сэргээх',c.post(g+'/restore',headers=h,json={'name':'сэргээсэн'}));copy=c.get('/api/schedules/'+str(r.json()['id']),headers=h).json();record('TC-15','Хуулбарын пар','ижил',len(copy['entries']),len(copy['entries'])==len(q['entries']) and copy['schedule']['status']=='draft')
    for fmt,sig in [('xlsx',b'PK'),('pdf',b'%PDF')]:
        r=check('A-11',fmt+' экспорт',c.get(g+'/export',headers=h,params={'format':fmt}));record('A-11',fmt+' файл',sig,r.content[:len(sig)],r.content.startswith(sig))
    def workbook(rows):
        w=Workbook();ws=w.active;ws.append(main.HEAD)
        for e in rows:ws.append([e[k] for k in main.FIELDS])
        b=io.BytesIO();w.save(b);return b.getvalue()
    check('A-12','Давхцалтай Excel бүхэлд нь татгалзах',c.post('/api/import/excel',headers=h,files={'file':('t.xlsx',workbook([base,base]))}),409)
    check('A-13','Зөв Excel импорт',c.post('/api/import/excel',headers=h,files={'file':('t.xlsx',workbook([base]))}))
    # Existing inconsistent database cannot publish.
    with main.conn() as db:
        bad=db.execute("INSERT INTO schedules(name,status) VALUES('bad','draft')").lastrowid
        for _ in range(2):db.execute('INSERT INTO entries(schedule_id,subject,grp,teacher,room,day,period) VALUES(?,?,?,?,?,?,?)',(bad,*[base[k] for k in main.FIELDS]))
    check('A-14','Зөрчилтэй ноорог нийтлэхгүй',c.post(f'/api/schedules/{bad}/publish',headers=h),409)
    start=time.perf_counter();r=c.post('/api/schedules/'+str(copy['schedule']['id'])+'/entries/'+str(copy['entries'][0]['id'])+'/check',headers=h,json={'period':1});elapsed=time.perf_counter()-start;record('TC-17','229 пар дээр урьдчилсан шалгалт < 2 сек','<2',round(elapsed,4),r.status_code==200 and elapsed<2)
    with main.conn() as db:
        stored=db.execute("SELECT pw FROM users WHERE username='manager'").fetchone()[0]
        fields=[row['name'] for table in ['teachers','student_groups','users'] for row in db.execute(f'PRAGMA table_info({table})')]
    record('TC-18','Нууц үг хэштэй',True,'$' in stored and 'manager123' not in stored,'$' in stored and 'manager123' not in stored)
    record('TC-19','Утас, хаяг, регистр хадгалахгүй',True,fields,not any(x in fields for x in ['phone','address','register']))
    with main.conn() as db:count=db.execute('SELECT COUNT(*) FROM entries WHERE schedule_id=?',(gen,)).fetchone()[0]
    record('TC-20','Дахин DB холболтоор унших',len(q['entries']),count,count==len(q['entries']))
    check('TC-23','Босго тохиргоо',c.put('/api/settings',headers=h,json={'comfortable_run':2,'group_window_limit':2}))
    r=c.get('/api/master',headers=h).json();record('TC-23','Босго хадгалагдсан',2,r['settings']['comfortable_run'],r['settings']['comfortable_run']==2)
    check('A-15','Үйлдлийн түүх',c.get('/api/audit',headers=a));check('A-16','Админ нөөцлөлт',c.get('/api/backup',headers=a));check('A-17','Менежерт backup хориглох',c.get('/api/backup',headers=h),403)
    check('A-18','Хэрэглэгч бүртгэх',c.post('/api/users',headers=a,json={'username':'newteacher','password':'newpass123','role':'teacher','name':'Тест багш','teacher_name':'Тест багш'}))
    check('A-19','CSS локал ажиллах',c.get('/assets/app.css'))
    result={'scope':'Түр SQLite, зохиомол 19 ангийн өгөгдөл, API автомат туршилт','passed':sum(x['passed'] for x in results),'total':len(results),'generation':{'classes':len(set(e['group'] for e in q['entries'])),'periods':len(q['entries']),'conflicts':len(q['conflicts']),'seconds':solver_seconds,'score':q['stats']['total_score'],'teacher_fatigue':q['stats']['fatigue_score'],'teacher_windows':q['stats']['teacher_windows'],'student_windows':q['stats']['window_periods']},'tests':results,'manual_pending':['TC-21: гурван бодит хэрэглэгчийн 10 минутын туршилт','TC-22: Chrome, Edge, бодит утасны UI шалгалт хүлээгдэж буй','TC-20: сургуулийн тогтмол нөөцлөлтийн үйл ажиллагаа']}
    Path('test_results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    print(result['passed'],'/',result['total']);raise SystemExit(0 if result['passed']==result['total'] else 1)
