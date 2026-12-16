"""Scheduling rules and deterministic, bounded randomized greedy optimization."""
from collections import defaultdict, Counter
import random, time

DAYS=range(1,6)
PERIODS=range(1,7)

def context(c):
    # SQLite-аас хуваарь шалгахад шаардлагатай мэдээллийг уншина.
    return {
        'teachers': {r['name']:dict(r) for r in c.execute('SELECT * FROM teachers')},
        'rooms': {r['name']:dict(r) for r in c.execute('SELECT * FROM rooms')},
        'groups': {r['name']:dict(r) for r in c.execute('SELECT * FROM student_groups')},
        'subjects': {r['name']:dict(r) for r in c.execute('SELECT * FROM subjects')},
        'availability': {(r['teacher'],r['day'],r['period']):r['state'] for r in c.execute('SELECT * FROM availability')},
        'settings': {r['key']:r['value'] for r in c.execute('SELECT * FROM settings')},
    }

def gap(ps):
    # Цонх цаг = эхний ба сүүлийн парын хоорондох хоосон пар.
    return max(ps)-min(ps)+1-len(set(ps)) if ps else 0

def longest(ps):
    # 1–6-р пар дундах хамгийн урт тасралтгүй дарааллыг олно.
    m=n=0
    for p in PERIODS:
        n=n+1 if p in ps else 0
        m=max(m,n)
    return m

def violation(code, message):
    return {'code':code,'message':message}

def static_rules(e, ctx):
    # Нэг хичээлд тохирох танхим, багшийн боломжийг шалгана.
    t,r,g,s=(ctx[k].get(e[f]) for k,f in [('teachers','teacher'),('rooms','room'),('groups','group'),('subjects','subject')])
    if not all((t,r,g,s)):
        return [violation('MASTER_MISSING','Багш, анги, танхим, хичээлийг бүртгэлээс сонгоно уу.')]
    out=[]
    if r['capacity']<g['size']:
        out.append(violation('ROOM_CAPACITY',f"{r['name']} танхим {g['name']} ангийн {g['size']} оюутанд хүрэлцэхгүй."))
    if s['kind']!=r['kind']:
        out.append(violation('ROOM_TYPE',f"{s['name']} хичээлд {s['kind']} төрлийн танхим шаардлагатай."))
    if ctx['availability'].get((e['teacher'],e['day'],e['period']))=='unavailable':
        out.append(violation('TEACHER_UNAVAILABLE',f"{e['teacher']} энэ цагт боломжгүй."))
    return out

def validate(entries,ctx):
    # Давхцал болон багшийн өдөр/долоо хоногийн дээд ачаалал.
    out=[]; occupied=set(); daily=Counter(); weekly=Counter()
    for e in entries:
        out+=static_rules(e,ctx)
        for f,code in [('teacher','TEACHER_CLASH'),('room','ROOM_CLASH'),('group','GROUP_CLASH')]:
            key=f,e[f],e['day'],e['period']
            if key in occupied: out.append(violation(code,f"{e[f]}: {e['day']}-р өдөр {e['period']}-р пар давхцсан."))
            occupied.add(key)
        daily[e['teacher'],e['day']]+=1; weekly[e['teacher']]+=1
    for (t,d),n in daily.items():
        if t in ctx['teachers'] and n>ctx['teachers'][t]['max_day']:
            out.append(violation('DAILY_LOAD',f'{t}: {d}-р өдрийн дээд ачаалал хэтэрсэн.'))
    for t,n in weekly.items():
        if t in ctx['teachers'] and n>ctx['teachers'][t]['max_week']:
            out.append(violation('WEEKLY_LOAD',f'{t}: долоо хоногийн дээд ачаалал хэтэрсэн.'))
    return out

def metrics(entries,ctx):
    # Бэлэн хувилбарын цонх, ядралт, ачааллын оноог тооцно.
    cfg=ctx['settings']; students=defaultdict(set); teachers=defaultdict(set); lectures=Counter()
    for e in entries:
        students[e['group'],e['day']].add(e['period'])
        teachers[e['teacher'],e['day']].add(e['period'])
        if ctx['subjects'].get(e['subject'],{}).get('kind')=='lecture': lectures[e['group'],e['day']]+=1
    report=[]
    for t in sorted({e['teacher'] for e in entries}):
        lim=ctx['teachers'].get(t,{'max_day':5,'max_week':24})
        ds=[]
        for d in DAYS:
            ps=teachers[t,d]; n=len(ps); run=longest(ps); w=gap(ps)
            fatigue=max(0,n-cfg['comfortable_day'])+max(0,run-cfg['comfortable_run'])
            ds.append({'day':d,'periods':n,'consecutive':run,'windows':w,'fatigue':fatigue})
        week=sum(x['periods'] for x in ds)
        report.append({'teacher':t,'weekly':week,'max_week':lim['max_week'],'max_day':lim['max_day'],
                       'minutes':week*cfg['period_minutes'],'longest':max(x['consecutive'] for x in ds),
                       'windows':sum(x['windows'] for x in ds),'fatigue':sum(x['fatigue'] for x in ds),'days':ds})
    student_windows=sum(gap(p) for p in students.values())
    tw=sum(r['windows'] for r in report); fatigue=sum(r['fatigue'] for r in report)
    misses=sum(1 for e in entries if any(k[0]==e['teacher'] and v=='preferred' for k,v in ctx['availability'].items()) and ctx['availability'].get((e['teacher'],e['day'],e['period']))!='preferred')
    balance=sum(max(len(students[g,d]) for d in DAYS)-min(len(students[g,d]) for d in DAYS) for g in {e['group'] for e in entries})
    lecture_excess=sum(max(0,n-cfg['lecture_limit']) for n in lectures.values())
    warnings=[{'group':g,'day':d,'windows':gap(ps),'lectures':lectures[g,d]} for (g,d),ps in students.items() if gap(ps)>cfg['group_window_limit'] or lectures[g,d]>cfg['lecture_limit']]
    score=student_windows*cfg['weight_group_gap']+tw*cfg['weight_teacher_gap']+fatigue*cfg['weight_fatigue']+misses*cfg['weight_preference']+balance*cfg['weight_balance']+lecture_excess*cfg['weight_lecture']
    return dict(window_periods=student_windows,teacher_windows=tw,fatigue_score=fatigue,preference_misses=misses,load_imbalance=balance,lecture_excess=lecture_excess,total_score=score,teachers=report,group_warnings=warnings)

def solve(rows,ctx,seconds=8):
    # 1. Түгжсэн хичээлүүдийг үлдээнэ; хугацаа, оролдлогын хязгаар тогтооно.
    start=time.monotonic(); deadline=start+min(max(seconds,1),30)
    rng=random.Random(117); fixed=[dict(x) for x in rows if x.get('is_locked')]; free=[dict(x) for x in rows if not x.get('is_locked')]
    if validate(fixed,ctx): return None,'Түгжсэн хичээлүүд зөрчилтэй',0
    tc=Counter(x['teacher'] for x in rows); gc=Counter(x['group'] for x in rows)
    for t,n in tc.items():
        lim=ctx['teachers'].get(t)
        if not lim or n>min(lim['max_week'],5*lim['max_day']):return None,f'{t}: долоо хоногийн ачаалал боломжгүй',0
    if any(n>30 for n in gc.values()):return None,'Ангийн нийт пар 30-аас их',0
    # 2. Хичээл бүрийн боломжит танхим, өдөр, парын жагсаалт.
    options=[]
    for e in free:
        cand=[]
        for r in ctx['rooms']:
            for d in DAYS:
                for p in PERIODS:
                    v={**e,'room':r,'day':d,'period':p,'violations':[]}
                    if not static_rules(v,ctx):cand.append((r,d,p))
        if not cand:return None,f"{e['subject']}: тохирох танхим эсвэл цаг байхгүй",0
        options.append((e,cand))
    best=None; best_score=float('inf'); attempts=0
    cfg=ctx['settings']
    # 3. Хичээлүүдийг өөр дарааллаар олон удаа байрлуулж үзнэ.
    while time.monotonic()<deadline and attempts<1000:
        attempts+=1; occ=set(); tp=defaultdict(set); gp=defaultdict(set); placed=[dict(x) for x in fixed]
        lc=Counter()
        def put(e):
            d,p=e['day'],e['period']
            for f in ('teacher','group','room'):occ.add((f,e[f],d,p))
            tp[e['teacher'],d].add(p);gp[e['group'],d].add(p)
            if ctx['subjects'][e['subject']]['kind']=='lecture':lc[e['group'],d]+=1
        for e in fixed:put(e)
        order=options[:];rng.shuffle(order);order.sort(key=lambda z:len(z[1])/(1+tc[z[0]['teacher']]+gc[z[0]['group']])+rng.random()*5)
        for e,cand in order:
            if time.monotonic()>deadline:break
            # Хатуу зөрчилтэй сонголтыг алгасаад бусдыг оноогоор үнэлнэ.
            choices=[]; t,g=e['teacher'],e['group']; kind=ctx['subjects'][e['subject']]['kind']
            pref=any(k[0]==t and v=='preferred' for k,v in ctx['availability'].items())
            for room,d,p in cand:
                if len(tp[t,d])>=ctx['teachers'][t]['max_day'] or any((f,x,d,p) in occ for f,x in [('teacher',t),('group',g),('room',room)]):continue
                ts,gs=tp[t,d],gp[g,d]
                penalty=(gap(ts|{p})-gap(ts))*cfg['weight_teacher_gap']+(gap(gs|{p})-gap(gs))*cfg['weight_group_gap']
                penalty+=cfg['weight_fatigue']*(max(0,len(ts)+1-cfg['comfortable_day'])+max(0,longest(ts|{p})-cfg['comfortable_run']))
                penalty+=cfg['weight_balance']*len(gs)+cfg['weight_lecture']*(kind=='lecture' and lc[g,d]>=cfg['lecture_limit'])
                penalty+=cfg['weight_preference']*(pref and ctx['availability'].get((t,d,p))!='preferred')
                choices.append((penalty+rng.random()*3,room,d,p))
            if not choices:break
            _,r,d,p=min(choices);v={**e,'room':r,'day':d,'period':p,'violations':[]};placed.append(v);put(v)
        # 4. Бүх хичээл орсон, зөрчилгүй хувилбаруудаас бага оноотойг хадгална.
        if len(placed)==len(rows) and not validate(placed,ctx):
            score=metrics(placed,ctx)['total_score']
            if score<best_score:best,best_score=placed,score
            if score==0:break
    return best, 'FEASIBLE' if best is not None else 'Хугацаанд хүчинтэй шийд олдсонгүй; өгөгдөл ба хугацааг шалгана уу',attempts
