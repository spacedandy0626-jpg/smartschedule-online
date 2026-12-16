"""SmartSchedule backend (FastAPI + SQLite).
Run:  pip install -r requirements.txt && uvicorn main:app --reload
Open: http://127.0.0.1:8000
"""
import base64, hashlib, hmac, io, json, os, random, secrets, sqlite3, time
from contextlib import contextmanager
from typing import Optional
import engine, data
import database
from database import conn, insert_id, DB, ONLINE
from fastapi.staticfiles import StaticFiles

from fastapi import Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from openpyxl import Workbook, load_workbook
from pydantic import BaseModel, Field
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib.enums import TA_CENTER
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

BASE = os.path.dirname(os.path.abspath(__file__))
SECRET_FILE = os.environ.get("SMART_SECRET", os.path.join(BASE, ".secret"))
PERIODS = 6
GROUPS = ['1-1', '1-2', '1-3', '1-4', '2-1', '2-2', '2-3', '2-4', '3-1', '3-2', '3-3', '3-4', '4-1', '4-2', '4-3', '4-4', '5-1', '5-2', '5-3']
FIELDS = ("subject", "group", "teacher", "room", "day", "period")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
HEAD = ["Хичээл", "Анги", "Багш", "Танхим", "Өдөр (1-5)", "Пар (1-6)"]

if ONLINE:
    secret = os.environ.get("SMART_SESSION_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("SMART_SESSION_SECRET must be at least 32 characters")
    SECRET = secret.encode()
else:
    if not os.path.exists(SECRET_FILE):
        with open(SECRET_FILE, "w") as f:
            f.write(secrets.token_hex(32))
    SECRET = open(SECRET_FILE).read().strip().encode()
    try: os.chmod(SECRET_FILE,0o600)
    except OSError: pass

app = FastAPI(title="SmartSchedule",version="1.2.1")


# ---------- database ----------

def hpw(pw, salt=None):
    salt = salt or secrets.token_hex(8)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 120_000).hex()


def vpw(pw, stored):
    return hmac.compare_digest(hpw(pw, stored.split("$")[0]), stored)


SAMPLE = [
    (1, 1, "Объект хандлагат програмчлал", "1-1", "Б.Ганбат", "Лаб-1"), (1, 2, "Өгөгдлийн сан", "1-1", "Д.Оюун", "Лаб-2"),
    (1, 3, "Физик", "1-2", "Э.Билгүүн", "201"), (2, 1, "Математик", "1-1", "Н.Саруул", "105"),
    (2, 2, "Уран зохиол", "1-2", "Ц.Номин", "204"), (2, 4, "Объект хандлагат програмчлал", "1-2", "Б.Ганбат", "Лаб-1"),
    (3, 1, "Өгөгдлийн сан", "1-2", "Д.Оюун", "Лаб-2"), (3, 2, "Физик", "1-1", "Э.Билгүүн", "201"),
    (3, 3, "Англи хэл", "1-1", "С.Тунгалаг", "110"), (4, 1, "Математик", "1-2", "Н.Саруул", "105"),
    (4, 3, "Уран зохиол", "1-1", "Ц.Номин", "204"), (4, 5, "Англи хэл", "1-2", "С.Тунгалаг", "110"),
    (5, 1, "Объект хандлагат програмчлал", "1-1", "Б.Ганбат", "Лаб-1"), (5, 2, "Өгөгдлийн сан", "1-2", "Д.Оюун", "Лаб-2"),
]


def init_db():
    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, pw TEXT, name TEXT, role TEXT);
        CREATE TABLE IF NOT EXISTS schedules(id INTEGER PRIMARY KEY, name TEXT, status TEXT DEFAULT 'draft');
        CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY, schedule_id INTEGER REFERENCES schedules(id) ON DELETE CASCADE,
          subject TEXT, grp TEXT, teacher TEXT, room TEXT, day INTEGER, period INTEGER, is_locked INTEGER DEFAULT 0);""")
        c.execute("UPDATE entries SET grp='1-1' WHERE grp='МТ-21'")
        c.execute("UPDATE entries SET grp='1-2' WHERE grp='МТ-22'")
        if not c.execute("SELECT 1 FROM users").fetchone():
            for u, p, n, r in [("admin", data.initial_password("admin"), "Админ", "admin"), ("manager", data.initial_password("manager"), "Сургалтын алба", "manager"),
                               ("student", data.initial_password("student"), "Оюутан", "student")]:
                c.execute("INSERT INTO users(username,pw,name,role) VALUES(?,?,?,?)", (u, hpw(p), n, r))
            sid = insert_id(c,"INSERT INTO schedules(name,status) VALUES('Жишээ хуваарь','published')")
            for d, p, s, g, t, r in SAMPLE:
                c.execute("INSERT INTO entries(schedule_id,subject,grp,teacher,room,day,period) VALUES(?,?,?,?,?,?,?)", (sid, s, g, t, r, d, p))


def ensure_admin():
    """Make sure an 'admin' account exists even if the DB was created earlier/without seed data.
    ADMIN_PASSWORD env var sets the password (default admin123). RESET_ADMIN=1 forces password+role reset."""
    pw = data.initial_password("admin") if ONLINE else os.environ.get("ADMIN_PASSWORD", "admin123")
    with conn() as c:
        u = c.execute("SELECT id FROM users WHERE username='admin'").fetchone()
        if not u:
            c.execute("INSERT INTO users(username,pw,name,role) VALUES('admin',?,'Админ','admin')", (hpw(pw),))
            print("[SmartSchedule] admin account created")
        elif os.environ.get("RESET_ADMIN") == "1":
            c.execute("UPDATE users SET pw=?, role='admin' WHERE username='admin'", (hpw(pw),))
            print("[SmartSchedule] admin password/role reset")


# Local runtime initializes immediately. Hosted runtime initializes once per worker
# on the first request (not during Vercel build/import).
import threading
init_lock = threading.Lock()
initialized = False

def initialize():
    global initialized
    with init_lock:
        if initialized:
            return
        init_db()
        ensure_admin()
        with conn() as c:
            data.setup(c,GROUPS,hpw)
        initialized = True

if not ONLINE:
    initialize()
else:
    from starlette.concurrency import run_in_threadpool
    @app.middleware("http")
    async def prepare_database(request, call_next):
        await run_in_threadpool(initialize)
        return await call_next(request)



# ---------- auth ----------
def mk_token(uid):
    p = base64.urlsafe_b64encode(json.dumps({"u": uid, "e": int(time.time()) + 8 * 3600}).encode()).decode()
    return p + "." + hmac.new(SECRET, p.encode(), "sha256").hexdigest()


def auth(authorization: Optional[str] = Header(None)):
    try:
        scheme, token = (authorization or "").split(" ", 1)
        if scheme.lower() != "bearer":
            raise ValueError
        p, sig = token.strip().split(".", 1)
        expected = hmac.new(SECRET, p.encode(), "sha256").hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ValueError
        data = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
        if int(data["e"]) < int(time.time()):
            raise ValueError
        with conn() as c:
            u = c.execute("SELECT * FROM users WHERE id=?", (int(data["u"]),)).fetchone()
        if not u:
            raise ValueError
        return dict(u)
    except Exception:
        raise HTTPException(401, "Нэвтрэх шаардлагатай")



def manager(u=Depends(auth)):
    if u["role"] not in ("manager", "admin"):
        raise HTTPException(403, "Энэ үйлдлийг зөвхөн менежер хийж чадна")
    return u


class Login(BaseModel):
    username: str
    password: str


@app.post("/api/auth/login")
def login(b: Login):
    name = b.username.strip()
    if not name or not b.password:
        raise HTTPException(422, "Нэвтрэх нэр болон нууц үгээ оруулна уу")
    with conn() as c:
        u = c.execute("SELECT * FROM users WHERE username=?", (name,)).fetchone()
    if not u or not vpw(b.password, u["pw"]):
        raise HTTPException(401, "Нэвтрэх нэр эсвэл нууц үг буруу байна")
    return {"token": mk_token(u["id"])}


@app.get("/api/auth/me")
def me(u=Depends(auth)):
    return {"name": u["name"], "role": u["role"], "teacher_name":u["teacher_name"],"group_name":u["group_name"]}


@app.get("/api/time-slots")
def time_slots(u=Depends(auth)):
    return [{"id": (d - 1) * PERIODS + p, "day": d, "period": p} for d in range(1, 6) for p in range(1, PERIODS + 1)]


# ---------- helpers ----------
def slot(sid):
    if not isinstance(sid, int) or not 1 <= sid <= 5 * PERIODS:
        raise HTTPException(422, "Цагийн сонголт буруу байна")
    return (sid - 1) // PERIODS + 1, (sid - 1) % PERIODS + 1


def ent(r):
    return {"id": r["id"], "subject": r["subject"], "group": r["grp"], "teacher": r["teacher"], "room": r["room"],
            "room_id": r["room"], "day": r["day"], "period": r["period"], "is_locked": bool(r["is_locked"]), "violations": []}


def find_conflicts(es):
    out = []
    for kind, lab, code in (("teacher", "Багш", "TEACHER_CLASH"), ("room", "Танхим", "ROOM_CLASH"), ("group", "Анги", "GROUP_CLASH")):
        m = {}
        for e in es:
            m.setdefault((e[kind], e["day"], e["period"]), []).append(e)
        for (v, d, p), l in m.items():
            if len(l) > 1:
                msg = f"{lab} {v}: {d}-р өдөр {p}-р парт давхцаж байна"
                out.append({"code": code, "message": msg})
                for e in l:
                    e["violations"].append(code)
    return out


def calc_stats(es, conf, ctx):
    m=engine.metrics(es,ctx);m["conflict_count"]=len(conf)
    m["total_score"]+=100*len(conf)
    return m


def full(c, sid, user=None):
    s = c.execute("SELECT * FROM schedules WHERE id=?", (sid,)).fetchone()
    if not s or (user and user["role"] not in ("manager", "admin") and s["status"] != "published"):
        raise HTTPException(404, "Хуваарь олдсонгүй")
    es = [ent(r) for r in c.execute("SELECT * FROM entries WHERE schedule_id=? ORDER BY day,period", (sid,))]
    ctx=engine.context(c)
    conf=engine.validate(es,ctx)
    find_conflicts(es)
    if user and user["role"]=="teacher":
        es=[e for e in es if e["teacher"]==user["teacher_name"]]
        conf=engine.validate(es,ctx)
    elif user and user["role"]=="student":
        es=[e for e in es if e["group"]==user["group_name"]]
        conf=engine.validate(es,ctx)
    return {"schedule": dict(s), "entries": es, "stats": calc_stats(es, conf,ctx), "conflicts": conf}


class EntryIn(BaseModel):
    subject: Optional[str] = None
    group: Optional[str] = None
    teacher: Optional[str] = None
    room: Optional[str] = None
    day: Optional[int] = None
    period: Optional[int] = None
    time_slot_id: Optional[int] = None
    room_id: Optional[str] = None  # accepted for compatibility, ignored


def merged(o, base=None):
    v, data = dict(base or {}), o.model_dump(exclude_none=True)
    if "time_slot_id" in data:
        v["day"], v["period"] = slot(data["time_slot_id"])
    for k in FIELDS:
        if k in data and not (k in ("day", "period") and "time_slot_id" in data):
            v[k] = data[k].strip() if isinstance(data[k], str) else data[k]
    for k in FIELDS:
        if v.get(k) in (None, ""):
            raise HTTPException(422, f"'{k}' талбар хоосон байна")
    if v["group"] not in GROUPS:
        raise HTTPException(422, "Анги нь зөвхөн өгөгдсөн 19 ангиас сонгогдоно")
    if not (1 <= v["day"] <= 5 and 1 <= v["period"] <= PERIODS):
        raise HTTPException(422, "Өдөр эсвэл пар буруу байна")
    return v


def clashes(c,sid,v,exclude=None):
    query="SELECT * FROM entries WHERE schedule_id=?"
    params=(sid,)
    if exclude is not None:
        query+=" AND id<>?"
        params+=(exclude,)
    rows=[ent(r) for r in c.execute(query,params)]
    return engine.validate(rows+[v],engine.context(c))

def draft(c,sid):
    r=c.execute("SELECT * FROM schedules WHERE id=?",(sid,)).fetchone()
    if not r: raise HTTPException(404,"Хуваарь олдсонгүй")
    if r["status"]=="published": raise HTTPException(409,"Нийтэлсэн хувилбарыг шууд засахгүй. Хувилбар хуулж ноорог үүсгэнэ үү.")


def entry_row(c, sid, eid):
    r = c.execute("SELECT * FROM entries WHERE id=? AND schedule_id=?", (eid, sid)).fetchone()
    if not r:
        raise HTTPException(404, "Хичээл олдсонгүй")
    return r


def reject(vio):
    raise HTTPException(409, {"message": "Давхцал үүснэ:\n" + "\n".join(x["message"] for x in vio), "violations": vio})


# ---------- schedules ----------
@app.get("/api/schedules")
def list_schedules(u=Depends(auth)):
    with conn() as c:
        q = "SELECT * FROM schedules" + ("" if u["role"] in ("manager", "admin") else " WHERE status='published'")
        return [dict(r) for r in c.execute(q + " ORDER BY id DESC")]


@app.get("/api/schedules/{sid}")
def get_schedule(sid: int, u=Depends(auth)):
    with conn() as c:
        return full(c, sid, u)


@app.delete("/api/schedules/{sid}")
def delete_schedule(sid: int, u=Depends(manager)):
    with conn() as c:
        draft(c,sid)
        data.audit(c,u,"delete_schedule",{"id":sid})
        c.execute("DELETE FROM schedules WHERE id=?", (sid,))
    return {"ok": True}


@app.post("/api/schedules/{sid}/publish")
def publish(sid: int, u=Depends(manager)):
    with conn() as c:
        draft(c,sid)
        detail=full(c,sid)
        if detail["conflicts"]:reject(detail["conflicts"])
        if not detail["entries"]:raise HTTPException(422,"Хоосон хуваарь нийтлэхгүй")
        c.execute("UPDATE schedules SET status='published' WHERE id=?", (sid,))
        data.notice(c,detail["entries"],f"«{detail['schedule']['name']}» хуваарь нийтлэгдлээ.")
        data.audit(c,u,"publish",{"id":sid})
    return {"ok": True}


class Gen(BaseModel):
    name: str = "Шинэ хуваарь"
    time_limit: int = Field(default=8,ge=1,le=30)
    keep_locked_from: Optional[int] = None
    source: str = "current"
    keep_locks: bool = True

@app.post("/api/schedules/generate")
def generate(b: Gen,u=Depends(manager)):
    t0=time.monotonic()
    with conn() as c:
        ctx=engine.context(c)
        src=b.keep_locked_from
        previous=full(c,src)["entries"] if src else []
        if not b.keep_locks:
            previous=[{**x,"is_locked":False} for x in previous]
        if b.source=="curriculum":
            rows=[]
            for r in c.execute("SELECT * FROM curriculum ORDER BY id"):
                rows.extend(dict(subject=r["subject"],group=r["grp"],teacher=r["teacher"],room="",day=1,period=1,is_locked=False) for _ in range(r["periods"]))
            for e in [x for x in previous if x["is_locked"]]:
                i=next((i for i,x in enumerate(rows) if not x["is_locked"] and all(x[k]==e[k] for k in ("subject","group","teacher"))),None)
                if i is None:raise HTTPException(422,"Түгжсэн хичээл сургалтын төлөвлөгөөнд байхгүй")
                rows[i]=e
        elif b.source=="current":
            if not src:raise HTTPException(422,"Эх хуваарь сонгоно уу")
            rows=previous
        else:raise HTTPException(422,"Эх өгөгдөл буруу")
        if not rows:raise HTTPException(422,"Хичээлийн өгөгдөл байхгүй")
        best,status,attempts=engine.solve(rows,ctx,b.time_limit)
        if best is None:raise HTTPException(422,status)
        sid=insert_id(c,"INSERT INTO schedules(name,status) VALUES(?,'draft')",(b.name.strip() or "Шинэ хуваарь",))
        c.executemany("INSERT INTO entries(schedule_id,subject,grp,teacher,room,day,period,is_locked) VALUES(?,?,?,?,?,?,?,?)", [(sid,e["subject"],e["group"],e["teacher"],e["room"],e["day"],e["period"],int(e["is_locked"])) for e in best])
        data.audit(c,u,"generate",{"id":sid,"count":len(best),"source":b.source})
        return {"schedule":dict(c.execute("SELECT * FROM schedules WHERE id=?",(sid,)).fetchone()),"solver":{"status":status,"seconds":round(time.monotonic()-t0,2),"attempts":attempts,"score":engine.metrics(best,ctx)["total_score"]}}

# ---------- entries ----------
@app.post("/api/schedules/{sid}/entries")
def add_entry(sid: int, o: EntryIn, u=Depends(manager)):
    with conn() as c:
        draft(c,sid)
        v = merged(o)
        if (vio := clashes(c, sid, v)):
            reject(vio)
        c.execute("INSERT INTO entries(schedule_id,subject,grp,teacher,room,day,period) VALUES(?,?,?,?,?,?,?)",
                  (sid, v["subject"], v["group"], v["teacher"], v["room"], v["day"], v["period"]))
        data.audit(c,u,"add_entry",{"schedule":sid})
        return full(c, sid)


@app.put("/api/schedules/{sid}/entries/{eid}")
def edit_entry(sid: int, eid: int, o: EntryIn, u=Depends(manager)):
    with conn() as c:
        draft(c,sid)
        r = entry_row(c, sid, eid)
        if r["is_locked"]:
            raise HTTPException(409, "Түгжсэн хичээлийг өөрчлөх боломжгүй")
        v = merged(o, ent(r) | {"group": r["grp"]})
        if (vio := clashes(c, sid, v, eid)):
            reject(vio)
        c.execute("UPDATE entries SET subject=?,grp=?,teacher=?,room=?,day=?,period=? WHERE id=?",
                  (v["subject"], v["group"], v["teacher"], v["room"], v["day"], v["period"], eid))
        data.audit(c,u,"edit_entry",{"schedule":sid,"entry":eid})
        return full(c, sid)


@app.post("/api/schedules/{sid}/entries/{eid}/check")
def check_entry(sid: int, eid: int, o: EntryIn, u=Depends(manager)):
    with conn() as c:
        r = entry_row(c, sid, eid)
        vio = clashes(c, sid, merged(o, ent(r)), eid)
    return {"ok": not vio, "violations": vio}


class Lock(BaseModel):
    locked: bool


@app.put("/api/schedules/{sid}/entries/{eid}/lock")
def lock_entry(sid: int, eid: int, b: Lock, u=Depends(manager)):
    with conn() as c:
        draft(c,sid)
        entry_row(c, sid, eid)
        data.audit(c,u,"lock",{"entry":eid,"locked":b.locked})
        c.execute("UPDATE entries SET is_locked=? WHERE id=?", (int(b.locked), eid))
    return {"ok": True}


@app.delete("/api/schedules/{sid}/entries/{eid}")
def delete_entry(sid: int, eid: int, u=Depends(manager)):
    with conn() as c:
        draft(c,sid)
        if entry_row(c, sid, eid)["is_locked"]:
            raise HTTPException(409, "Түгжсэн хичээлийг устгах боломжгүй")
        c.execute("DELETE FROM entries WHERE id=?", (eid,))
        data.audit(c,u,"delete_entry",{"entry":eid})
        return full(c, sid)


# ---------- excel ----------
def pdf_response(rows, name):
    font_path = os.path.join(BASE, "DejaVuSans.ttf")
    if os.path.exists(font_path):
        try:
            pdfmetrics.registerFont(TTFont("DejaVu", font_path))
            font_name = "DejaVu"
        except Exception:
            font_name = "Helvetica"
    else:
        font_name = "Helvetica"
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), rightMargin=24, leftMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    styles["Title"].fontName=font_name
    story = [Paragraph("SmartSchedule - Хичээлийн хуваарь", styles["Title"]), Spacer(1, 12)]
    data = [HEAD] + [[str(v) for v in row] for row in rows]
    table = Table(data, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#344d3c")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#d8ddd5")),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f3f6f0")]),
        ("ALIGN", (4, 1), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, -1), font_name),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.append(table)
    doc.build(story)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{name}"'})


def xlsx_response(rows, name):
    wb = Workbook()
    ws = wb.active
    ws.append(HEAD)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(buf, media_type=XLSX, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@app.get("/api/schedules/{sid}/export")
def export(sid: int, format: str = "xlsx", u=Depends(auth)):
    if format not in ("xlsx", "pdf"):
        raise HTTPException(422, "Экспортын формат буруу байна")
    with conn() as c:
        es = full(c, sid, u)["entries"]
    rows = [[e["subject"], e["group"], e["teacher"], e["room"], e["day"], e["period"]] for e in es]
    if format == "pdf":
        return pdf_response(rows, f"schedule_{sid}.pdf")
    return xlsx_response(rows, f"schedule_{sid}.xlsx")


@app.get("/api/import/template")
def import_template(u=Depends(manager)):
    return xlsx_response([["Математик", "1-1", "Н.Саруул", "105", 1, 1]], "import_template.xlsx")


@app.post("/api/import/excel")
async def import_excel(file: UploadFile = File(...), u=Depends(manager)):
    try:
        rows = list(load_workbook(io.BytesIO(await file.read()), read_only=True).active.iter_rows(min_row=2, values_only=True))
    except Exception:
        raise HTTPException(422, "Excel файлыг уншиж чадсангүй")
    good, errors = [], []
    for i, r in enumerate(rows, start=2):
        if not r or all(x in (None, "") for x in r):
            continue
        try:
            s, g, t, rm, d, p = r[:6]
            v = {"subject": str(s).strip(), "group": str(g).strip(), "teacher": str(t).strip(), "room": str(rm).strip(), "day": int(d), "period": int(p)}
            if not all(v[k] and v[k] != "None" for k in ("subject", "group", "teacher", "room")) or not (1 <= v["day"] <= 5 and 1 <= v["period"] <= PERIODS):
                raise ValueError
            if v["group"] not in GROUPS:
                raise ValueError
            good.append(v)
        except Exception:
            errors.append(f"{i}-р мөр буруу байна")
    if errors or not good:
        raise HTTPException(422, {"errors": errors or ["Мөр олдсонгүй"]})
    with conn() as c:
        vio=engine.validate(good,engine.context(c))
        if vio:reject(vio)
        sid = insert_id(c,"INSERT INTO schedules(name,status) VALUES(?,'draft')", ("Импорт " + time.strftime("%Y-%m-%d %H:%M"),))
        for v in good:
            c.execute("INSERT INTO entries(schedule_id,subject,grp,teacher,room,day,period) VALUES(?,?,?,?,?,?,?)",
                      (sid, v["subject"], v["group"], v["teacher"], v["room"], v["day"], v["period"]))
        data.audit(c,u,"import",{"schedule":sid,"count":len(good)})
    return {"imported": {"schedule_id": sid, "rows": len(good), "skipped": len(errors)}}


@app.get("/api/health")
def health():
    with conn() as c:
        c.execute("SELECT 1")
    return {"status":"ok","database":"postgresql" if ONLINE else "sqlite","version":"1.2.1"}

@app.get("/")
def index():
    return FileResponse(os.path.join(BASE, "index.html"))


from management import register
register(app,conn,auth,manager,hpw,full,DB)
app.mount("/assets",StaticFiles(directory=os.path.join(BASE,"assets")),name="assets")

@app.on_event("startup")
def start_backup():
    if not ONLINE:
        import backup
        backup.start(DB)
