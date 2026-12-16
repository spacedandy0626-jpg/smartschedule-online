const DAYS=["Даваа","Мягмар","Лхагва","Пүрэв","Баасан"], START=["07:40","09:20","11:00","12:50","14:30","16:10"];
let token=localStorage.getItem("tok"), user=null, cur=null, slots=[], slotId={}, dragged=null;
const $=id=>document.getElementById(id);

async function api(path,opt={}){
  const r=await fetch(path,{...opt,headers:{...(opt.body&&!(opt.body instanceof FormData)?{"Content-Type":"application/json"}:{}),...(token?{Authorization:"Bearer "+token}:{}),...(opt.headers||{})}});
  if(r.status===401){logout();throw new Error("Нэвтрэх шаардлагатай")}
  const ct=r.headers.get("content-type")||"";
  const body=ct.includes("json")?await r.json():await r.blob();
  if(!r.ok){
    const d=body&&body.detail;
    const message=typeof d==="string"?d:
      (d&&typeof d==="object"?(d.message||[...(d.errors||[]),...(d.messages||[])].join("\\n")):null) ||
      (body&&body.message) || `Серверийн алдаа (${r.status})`;
    const err=new Error(message);err.status=r.status;err.detail=d;throw err;
  }
  return body;
}
function note(t,cls="ok"){
  $("msg").innerHTML="";
  if(!t)return;
  const box=document.createElement("div"); box.className="notice "+cls; box.textContent=String(t); $("msg").appendChild(box);
}
async function login(){
  try{
    const r=await fetch("/api/auth/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({username:$("u").value,password:$("pw").value})});
    const j=await r.json(); if(!r.ok)throw new Error(j.detail);
    token=j.token; localStorage.setItem("tok",token); start();
  } catch(e){$("lerr").textContent=e.message==="Failed to fetch"?"Сервер асаалттай эсэхийг шалгана уу.":e.message;$("lerr").classList.remove("hide")}
}
function logout(){localStorage.removeItem("tok");location.reload()}
let page="schedule";
const roleNames={manager:"Менежер",admin:"Админ",teacher:"Багш",student:"Оюутан"};
async function showPage(next,kind){
  page=next;
  const sections={schedule:["scheduleTools","scheduleStatus","schedulePanel","editHint"],create:["mgr"],master:["masterPanel"],load:["loadPanel","stats"],notices:["notificationPanel"]};
  Object.values(sections).flat().forEach(id=>$(id).classList.toggle("hide",!sections[next].includes(id)));
  for(const k of Object.keys(sections)) $("nav"+k[0].toUpperCase()+k.slice(1)).classList.toggle("active",k===next);
  const titles={schedule:["Хичээлийн хуваарь","Анги, багш эсвэл танхим сонгож хуваариа харна."],create:["Хуваарь боловсруулах","Дараах гурван алхмаар хуваарь бэлтгэнэ."],master:["Бүртгэл","Ангиллаа сонгож мэдээллээ засна."],load:["Багшийн ачаалал","Өдрийн пар, дараалсан хичээл болон цонх цагийг шалгана."],notices:["Мэдэгдэл","Нийтэлсэн хуваарийн шинэ мэдээлэл."]};
  $("pageTitle").textContent=titles[next][0];$("pageHint").textContent=titles[next][1];
  if(next==="master"){await reloadMaster();await showMaster(kind||tabKind)}
  if(next==="notices")await loadNotices();
  if(next==="create")$("masterCounts").textContent=(master.groups||[]).length+" анги · "+(master.teachers||[]).length+" багш · "+(master.curriculum||[]).length+" төлөвлөгөө";
  if(next==="schedule"&&!isMgr())$("editHint").classList.add("hide");
}
function renderStatus(){
  const box=$("scheduleStatus");box.innerHTML="";
  if(!cur){box.textContent="Хуваарь байхгүй.";return}
  const draft=cur.schedule.status==="draft";
  const title=document.createElement("b");title.textContent=cur.schedule.name+" — "+(draft?"Ноорог (хараахан нийтлээгүй)":"Нийтэлсэн хуваарь");box.append(title);
  if(!isMgr())return;
  function add(label,handler,primary=false){const b=document.createElement("button");b.className="btn"+(primary?" btn-primary":"");b.textContent=label;b.onclick=handler;box.append(b)}
  if(draft){add("Нийтлэх",publish,true);add("Устгах",del)}
  else add("Хуулж засах",async()=>{await restoreVersion();await showPage("schedule")},true);
}
async function start(){
  try{user=await api("/api/auth/me")}catch(e){if(e.status!==401)note(e.message,"err");return}
  $("login").classList.add("hide");$("app").classList.remove("hide");
  $("who").textContent=user.name+" · "+(roleNames[user.role]||user.role);
  const mgrRole=["manager","admin"].includes(user.role); for(const id of ["navCreate","navMaster","navLoad"])$(id).classList.toggle("hide",!mgrRole);$("navNotices").classList.toggle("hide",mgrRole);
  slots=await api("/api/time-slots"); slots.forEach(s=>slotId[s.day+"-"+s.period]=s.id);
  if(mgrRole)await reloadMaster();
  else {
    if(user.role==="teacher"){$("mode").value="teacher";$("navLoad").classList.remove("hide");} $("mode").disabled=true; }
  await refreshList();await showPage("schedule");
}
async function refreshList(selectId){
  const list=await api("/api/schedules");
  $("sch").innerHTML="";
  list.forEach(s=>$("sch").add(new Option(s.name+" · "+(s.status==="draft"?"Ноорог":"Нийтэлсэн"),s.id)));
  if(list.length){const id=selectId||list[0].id;$("sch").value=id;await loadSchedule(id)}
  else{cur=null;render()}
}
async function loadSchedule(id){if(!id)return;cur=await api("/api/schedules/"+id);fillFilter();render()}
function fillFilter(){
  if(!cur)return;
  const m=$("mode").value, key={group:"group",teacher:"teacher",room:"room"}[m];
  const vals=(key==="group"&&isMgr()?(master.groups||[]).map(x=>x.name):[...new Set(cur.entries.map(e=>e[key]))].sort());
  const old=$("flt").value;$("flt").innerHTML="";
  vals.forEach(v=>$("flt").add(new Option(v,v)));if(vals.includes(old))$("flt").value=old;
}
function stat(label,value,tone=""){
  const el=document.createElement("div");
  el.className="rounded-xl border border-[#e8e5de] bg-white px-4 py-3";
  const val=document.createElement("div");
  val.className="text-2xl font-semibold tracking-tight "+(tone==="bad"?"text-[#a64f45]":tone==="good"?"text-[#4c7052]":"text-[#33372f]");
  val.textContent=value;
  const cap=document.createElement("div");cap.className="mt-1 text-[11px] font-medium text-[#89887e]";cap.textContent=label;
  el.append(val,cap);return el;
}
function render(){
  const g=$("grid"), empty=$("empty");renderStatus();
  if(!cur){
    g.innerHTML="";$("stats").innerHTML="";$("conf").innerHTML="";
    empty.classList.remove("hidden");$("addbtn").classList.add("hide");$("teacherLoad").innerHTML="";$("groupWarnings").innerHTML="";return;
  }
  empty.classList.add("hidden");
  const s=cur.stats; $("stats").innerHTML="";renderLoad(s);$("addbtn").classList.toggle("hide",!canEdit());
  $("stats").append(
    stat("Давхцал",s.conflict_count,s.conflict_count>0?"bad":"good"),
    stat("Сурагчийн цонх цаг",s.window_periods),
    stat("Багшийн ядралтын индекс",s.fatigue_score),
    stat("Хүссэн цагаас зөрсөн",s.preference_misses),
    stat("Ангийн өдрийн ачааллын зөрүү",s.load_imbalance),
    stat("Хуваарийн үнэлгээ (бага нь сайн)",s.total_score)
  );
  $("conf").innerHTML="";
  if(cur.conflicts.length){
    const box=document.createElement("div");box.className="notice err";
    const title=document.createElement("b");title.textContent="Шалгах шаардлагатай зөрчил";
    const ul=document.createElement("ul");ul.className="mt-2 list-disc pl-5";
    cur.conflicts.forEach(c=>{const li=document.createElement("li");li.textContent=c.message;ul.appendChild(li)});
    box.append(title,ul);$("conf").appendChild(box);
  }
  const key=$("mode").value, val=$("flt").value, mgr=canEdit();
  let h="<thead><tr><th>Пар</th>"+DAYS.map(d=>`<th>${d}</th>`).join("")+"</tr></thead><tbody>";
  for(let p=1;p<=6;p++){
    h+=`<tr><td><b>${p}-р пар</b><br><span class="text-[11px]">${START[p-1]}</span></td>`;
    for(let d=1;d<=5;d++){
      const items=cur.entries.filter(e=>e[key]===val&&e.day===d&&e.period===p);
      h+=`<td data-d="${d}" data-p="${p}" ondragover="over(event)" ondragleave="leave(event)" ondrop="drop(event)">`;
      h+="</td>";
    }
    h+="</tr>";
  }
  h+="</tbody>";g.innerHTML=h;
  // Cards are added after the table markup is present.
  for(const e of cur.entries.filter(e=>e[key]===val)){
    const cell=g.querySelector(`td[data-d="${e.day}"][data-p="${e.period}"]`);
    if(!cell)continue;
    cell.appendChild(mkCard(e,key,mgr));
  }
  if(view==="month")renderMonth();
}
async function generate(){
  $("genbtn").disabled=true;note("Хуваарийг тооцоолж байна…","ok");
  try{const source=$("gensource").value,keep=cur&&(source==="current"||$("keepLocks").checked)?cur.schedule.id:null;
    const r=await api("/api/schedules/generate",{method:"POST",body:JSON.stringify({name:$("gname").value,time_limit:+$("tl").value,keep_locked_from:keep,keep_locks:$("keepLocks").checked,source})});
    note("Хуваарь үүслээ. Одоо шалгаад нийтлээрэй.");await refreshList(r.schedule.id);await showPage("schedule");
  }catch(e){note(e.message,"err")} $("genbtn").disabled=false;
}
function drag(ev,id){dragged=cur.entries.find(e=>e.id===id);ev.dataTransfer.setData("text",id)}
async function over(ev){
  ev.preventDefault();if(!dragged)return;const td=ev.currentTarget;if(td.dataset.chk)return;td.dataset.chk=1;
  const sid=slotId[td.dataset.d+"-"+td.dataset.p];
  try{const c=await api(`/api/schedules/${cur.schedule.id}/entries/${dragged.id}/check`,{method:"POST",body:JSON.stringify({time_slot_id:sid,room_id:dragged.room_id})});
    td.classList.add(c.ok?"drop":"no");td.title=c.violations.map(v=>v.code+": "+v.message).join("\n");
  }catch{}
}
function leave(ev){const td=ev.currentTarget;td.classList.remove("drop","no");delete td.dataset.chk}
async function drop(ev){
  ev.preventDefault();const td=ev.currentTarget;leave(ev);if(!dragged)return;
  const sid=slotId[td.dataset.d+"-"+td.dataset.p],e=dragged;dragged=null;
  try{cur=await api(`/api/schedules/${cur.schedule.id}/entries/${e.id}`,{method:"PUT",body:JSON.stringify({time_slot_id:sid,room_id:e.room_id})});render();note("Хичээлийн цаг шинэчлэгдлээ.");}
  catch(x){const v=(x.detail&&x.detail.violations||[]).map(v=>v.code+": "+v.message).join("\n");note((x.message||"")+(v?"\n"+v:""),"err")}
}
async function toggleLock(id,val){try{await api(`/api/schedules/${cur.schedule.id}/entries/${id}/lock`,{method:"PUT",body:JSON.stringify({locked:val})});await loadSchedule(cur.schedule.id)}catch(e){note(e.message,"err")}}
async function publish(){if(!cur||!confirm("Энэ хуваарийг багш, оюутанд нийтлэх үү?"))return;try{await api(`/api/schedules/${cur.schedule.id}/publish`,{method:"POST"});note("Хуваарь нийтлэгдлээ.");await refreshList(cur.schedule.id)}catch(e){note(e.message,"err")}}
async function del(){if(!cur||!confirm("Энэ хуваарийг устгах уу?"))return;try{await api("/api/schedules/"+cur.schedule.id,{method:"DELETE"});await refreshList()}catch(e){note(e.message,"err")}}
async function dl(url,name){try{const b=await api(url);const a=document.createElement("a");const file=b instanceof Blob?b:new Blob([JSON.stringify(b,null,2)],{type:"application/json"});a.href=URL.createObjectURL(file);a.download=url==="/api/backup"&&!(b instanceof Blob)?"smartschedule_backup.json":name;a.click();URL.revokeObjectURL(a.href)}catch(e){note(e.message,"err")}}
function exp(f){if(cur)dl(`/api/schedules/${cur.schedule.id}/export?format=${f}`,`schedule_${cur.schedule.id}.${f}`)}
async function importXlsx(inp){
  const f=inp.files[0];if(!f)return;const fd=new FormData();fd.append("file",f);
  try{const r=await api("/api/import/excel",{method:"POST",body:fd});note("Импорт амжилттай: "+r.imported.rows+" мөр.");await refreshList(r.imported.schedule_id);await showPage("schedule")}
  catch(e){note(e.message,"err")}inp.value="";
}
$("pw").addEventListener("keydown",e=>{if(e.key==="Enter")login()});
// ---- Schedule editing (saved on the server) ----
const DAYS7=[...DAYS,"Бямба","Ням"];
let view="week",mY,mM,selD,ed=null,pi=0,pt;
const esc=s=>String(s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ds=d=>d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-"+String(d.getDate()).padStart(2,"0");
const isMgr=()=>["manager","admin"].includes(user.role);
const canEdit=()=>isMgr()&&cur?.schedule.status==="draft";
async function delEntry(e){
  if(!confirm(`"${e.subject}" хичээлийг устгах уу?`))return;
  try{cur=await api(`/api/schedules/${cur.schedule.id}/entries/${e.id}`,{method:"DELETE"});fillFilter();render();note("Хичээл устгагдлаа.")}
  catch(x){note(x.message,"err")}
}
function openEd(e,pre){
  if(!canEdit()){note("Засахын тулд ноорог хувилбар нээнэ үү.","err");return}
  ed=e||null;const key=$("mode").value,val=$("flt").value,p=pre||{};
  $("mt").textContent=e?"Хичээл засах":"Хичээл нэмэх";
  $("f_sub").value=e?e.subject:"";
  $("f_grp").innerHTML="";
  const groups=(master.groups||[]).map(x=>x.name);groups.forEach(g=>$("f_grp").add(new Option(g,g)));
  const selectedGroup=e?e.group:(key==="group"?val:"");
  $("f_grp").value=groups.includes(selectedGroup)?selectedGroup:groups[0];
  $("f_tch").value=e?e.teacher:(key==="teacher"?val:"");
  $("f_rm").value=e?e.room:(key==="room"?val:"");
  $("f_day").value=e?e.day:(p.day||1);$("f_per").value=e?e.period:(p.period||1);
  for(const [id,k] of [["dl_g","groups"],["dl_t","teachers"],["dl_r","rooms"],["dl_s","subjects"]])
    $(id).innerHTML=(master[k]||[]).map(x=>x.name).sort().map(v=>`<option value="${esc(v)}">`).join("");
  $("ferr").classList.add("hide");$("modal").classList.remove("hide");$("f_sub").focus();
}
function closeEd(){$("modal").classList.add("hide");ed=null}
async function saveEd(){
  const o={subject:$("f_sub").value.trim(),group:$("f_grp").value.trim(),teacher:$("f_tch").value.trim(),room:$("f_rm").value.trim(),day:+$("f_day").value,period:+$("f_per").value};
  const err=m=>{$("ferr").textContent=m;$("ferr").classList.remove("hide")};
  if(!o.subject||!o.group||!o.teacher||!o.room){err("Бүх талбарыг бөглөнө үү.");return}
  const was=ed,url=`/api/schedules/${cur.schedule.id}/entries`;
  try{cur=was?await api(`${url}/${was.id}`,{method:"PUT",body:JSON.stringify(o)}):await api(url,{method:"POST",body:JSON.stringify(o)})}
  catch(x){err(x.message);return}
  closeEd();fillFilter();
  const key=$("mode").value;if([...$("flt").options].some(x=>x.value===o[key]))$("flt").value=o[key];
  render();note(was?"Хичээл шинэчлэгдлээ.":"Хичээл нэмэгдлээ.");
}
function mkCard(e,key,mgr){
  const card=document.createElement("div");
  card.className="slot-card "+(e.is_locked?"locked ":"")+(e.violations.length?"bad":"");
  if(mgr&&!e.is_locked){card.draggable=true;card.ondragstart=ev=>drag(ev,e.id)}
  const sub=document.createElement("div");sub.className="font-semibold leading-4 text-[#354337]";sub.textContent=e.subject;
  const det=document.createElement("div");det.className="mt-1 leading-4 text-[#77776e]";
  det.textContent=(key==="teacher"?e.group:e.teacher)+" · "+e.room+((key==="group"||key==="room")?"":" · "+e.group);
  card.append(sub,det);
  const bar=document.createElement("div");bar.className="mt-2 flex flex-wrap gap-3";
  const mk=(t,f)=>{const b=document.createElement("button");b.className="cact";b.textContent=t;b.onclick=f;bar.append(b)};
  if(mgr)mk(e.is_locked?"Түгжсэн 🔒":"Түгжих 🔓",()=>toggleLock(e.id,!e.is_locked));
  if(mgr&&!e.is_locked){mk("Засах",()=>openEd(e));mk("Устгах",()=>delEntry(e))}
  card.append(bar);
  if(e.violations.length){const w=document.createElement("div");w.className="mt-1 text-[10px] text-[#a64f45]";w.textContent="Зөрчилтэй — мэдээллийг шалгана уу";card.append(w)}
  return card;
}
function setView(v){
  view=v;$("weekv").classList.toggle("hide",v!=="week");$("monthv").classList.toggle("hide",v!=="month");
  $("vw").classList.toggle("active",v==="week");$("vm").classList.toggle("active",v==="month");
  $("vttl").textContent=v==="week"?"Долоо хоногийн хуваарь":"Сарын хуваарь";
  $("vhint").textContent=v==="week"?"Нэг нүд нь тухайн өдрийн нэг пар.":"Өдөр дээр дарж тухайн өдрийн хуваарийг харна уу.";
  render();
}
function navMonth(d){
  const x=new Date(mY,mM+d,1),t=new Date();mY=x.getFullYear();mM=x.getMonth();
  selD=(t.getFullYear()===mY&&t.getMonth()===mM)?ds(t):ds(x);renderMonth();
}
function goToday(){const t=new Date();mY=t.getFullYear();mM=t.getMonth();selD=ds(t);renderMonth()}
function pick(id){selD=id;const [y,m]=id.split("-").map(Number);mY=y;mM=m-1;renderMonth()}
function addOnDay(){const [y,m,d]=selD.split("-").map(Number);openEd(null,{day:(new Date(y,m-1,d).getDay()+6)%7+1})}
function renderMonth(){
  if(!cur)return;
  $("mttl").textContent=`${mY} оны ${mM+1}-р сар`;
  const key=$("mode").value,val=$("flt").value,es=cur.entries.filter(e=>e[key]===val);
  const off=(new Date(mY,mM,1).getDay()+6)%7,rows=Math.ceil((off+new Date(mY,mM+1,0).getDate())/7),today=ds(new Date());
  let h=DAYS7.map(d=>`<div class="cal-h">${d.slice(0,3)}</div>`).join("");
  for(let i=0;i<rows*7;i++){
    const d=new Date(mY,mM,1-off+i),id=ds(d),wd=(d.getDay()+6)%7+1;
    const it=es.filter(e=>e.day===wd).sort((a,b)=>a.period-b.period);
    h+=`<button class="cal-d ${d.getMonth()!==mM?"out ":""}${id===today?"today ":""}${id===selD?"sel":""}" onclick="pick('${id}')" aria-label="${id}"><span class="num">${d.getDate()}</span>`
      +it.slice(0,2).map(e=>`<span class="chip">${esc(e.subject)}</span>`).join("")+(it.length>2?`<span class="more">+${it.length-2}</span>`:"")
      +(it.length&&it.length<=2?"":"")+`</button>`;
  }
  $("cal").innerHTML=h;renderDay();
}
function renderDay(){
  const [yy,mo,dd]=selD.split("-").map(Number),wd=(new Date(yy,mo-1,dd).getDay()+6)%7+1;
  $("dttl").textContent=`${yy} оны ${mo}-р сарын ${dd} · ${DAYS7[wd-1]}`;
  $("dadd").classList.toggle("hide",wd>5||!canEdit());
  const box=$("dbody");box.innerHTML="";
  if(wd>5){box.innerHTML='<p class="py-6 text-center text-sm text-[#85847b]">Амралтын өдөр · хичээл байхгүй.</p>';return}
  const key=$("mode").value,val=$("flt").value,mgr=canEdit();
  for(let p=1;p<=6;p++){
    const its=cur.entries.filter(e=>e[key]===val&&e.day===wd&&e.period===p);
    const row=document.createElement("div");row.className="grid grid-cols-[72px_1fr] items-start gap-3 rounded-xl border border-[#eeece6] p-3";
    const lab=document.createElement("div");lab.className="text-xs text-[#74746c]";lab.innerHTML=`<b>${p}-р пар</b><br>${START[p-1]}`;
    const body=document.createElement("div");
    its.forEach(e=>body.appendChild(mkCard(e,key,mgr)));
    if(!its.length&&mgr){const b=document.createElement("button");b.className="text-xs text-[#85847b] hover:text-[#344d3c]";b.textContent="Чөлөөтэй · + нэмэх";b.onclick=()=>openEd(null,{day:wd,period:p});body.appendChild(b)}
    row.append(lab,body);box.appendChild(row);
  }
}
let master={}, tabKind="teachers";
const specs={
 teachers:["Багш","name","max_day","max_week"],
 groups:["Анги","name","size"],
 rooms:["Танхим","name","capacity","kind"],
 subjects:["Хичээл","name","kind","credits"],
 curriculum:["Сургалтын төлөвлөгөө","subject","grp","teacher","periods"],
 availability:["Багшийн боломжтой цаг","teacher","day","period","state"],
 settings:["Тохиргоо"],users:["Хэрэглэгч"],audit:["Үйлдлийн түүх"],backup:["Нөөцлөлт"]
};
const labels={name:"Нэр / код",max_day:"Өдөрт дээд пар",max_week:"7 хоногт дээд пар",size:"Оюутны тоо",capacity:"Багтаамж",kind:"Төрөл",credits:"Кредит",subject:"Хичээл",grp:"Анги",teacher:"Багш",periods:"7 хоногт пар",day:"Өдөр",period:"Пар",state:"Төлөв",comfortable_day:"Өдөрт тав тухтай пар",comfortable_run:"Дараалсан парын босго",period_minutes:"Нэг парын минут",group_window_limit:"Ангийн цонхны босго",lecture_limit:"Өдрийн лекцийн босго",weight_group_gap:"Ангийн цонх жин",weight_teacher_gap:"Багшийн цонх жин",weight_fatigue:"Ядралт жин",weight_preference:"Хүссэн цаг жин",weight_balance:"Тэнцвэр жин",weight_lecture:"Лекцийн илүүдэл жин",username:"Нэвтрэх нэр",password:"Нууц үг",role:"Эрх",teacher_name:"Холбогдох багш",group_name:"Холбогдох анги"};
const numbers=new Set(["max_day","max_week","size","capacity","credits","periods","day","period",...Object.keys(labels).filter(x=>x.startsWith("weight_")||["comfortable_day","comfortable_run","period_minutes","group_window_limit","lecture_limit"].includes(x))]);
const valLabel={lecture:"Лекц",lab:"Лаборатори",seminar:"Семинар",preferred:"Хүссэн цаг",unavailable:"Боломжгүй",admin:"Админ",manager:"Менежер",student:"Оюутан",teacher:"Багш"};
function field(k,v="",opts=null){
 if(!opts)opts=k==="day"?[1,2,3,4,5]:k==="period"?[1,2,3,4,5,6]:k==="kind"?["lecture","lab","seminar"]:k==="state"?["unavailable","preferred"]:k==="role"?["teacher","student","manager","admin"]:["teacher","teacher_name"].includes(k)?(master.teachers||[]).map(x=>x.name):["grp","group_name"].includes(k)?(master.groups||[]).map(x=>x.name):k==="subject"?(master.subjects||[]).map(x=>x.name):null;
 return '<label>'+esc(labels[k]||k)+(opts?'<select class="field" name="'+k+'">'+opts.map(x=>'<option value="'+esc(x)+'" '+(String(x)===String(v)?"selected":"")+'>'+esc(k==="day"?DAYS[x-1]:k==="period"?x+"-р пар":valLabel[x]||x)+'</option>').join("")+'</select>':'<input class="field" name="'+k+'" type="'+(numbers.has(k)?"number":k==="password"?"password":"text")+'" value="'+esc(v)+'" required>')+'</label>';
}
async function reloadMaster(){master=await api("/api/master");}
async function toggleMaster(){const p=$("masterPanel");p.classList.toggle("hide");if(!p.classList.contains("hide")){await reloadMaster();showMaster(tabKind);p.scrollIntoView({behavior:"smooth",block:"start"})}}
function getRow(form){return Object.fromEntries([...new FormData(form)].map(([k,v])=>[k,numbers.has(k)?Number(v):String(v).trim()]));}
function tableHtml(fields,rows,actions=false){return '<div class="ss-scroll"><table class="ss-table"><thead><tr>'+fields.map(k=>'<th>'+esc(labels[k]||k)+'</th>').join("")+(actions?'<th>Үйлдэл</th>':'')+'</tr></thead><tbody>'+rows.map((r,i)=>'<tr>'+fields.map(k=>'<td>'+esc(valLabel[r[k]]||r[k]||"—")+'</td>').join("")+(actions?'<td><button class="btn" onclick="editMaster('+i+')">Засах</button> <button class="btn" onclick="deleteMaster('+i+')">Устгах</button></td>':'')+'</tr>').join("")+'</tbody></table></div>';}
function masterForm(kind,row={}){const keys=specs[kind].slice(1);return '<form class="ss-form" id="masterForm">'+keys.map(k=>field(k,row[k]??({max_day:6,max_week:24,size:25,capacity:35,credits:3,periods:2,day:1,period:1}[k]??""))).join("")+'<button class="btn btn-primary" type="submit">Хадгалах</button><button class="btn" type="button" onclick="showMaster(tabKind)">Цэвэрлэх</button></form>'}
async function showMaster(k){
 tabKind=k;
 $("masterTabs").innerHTML=Object.entries(specs).filter(([x])=>!["users","audit","backup"].includes(x)||user.role==="admin").map(([x,a])=>'<button class="btn '+(x===k?"btn-primary":"")+'" onclick="showMaster(\''+x+'\')">'+a[0]+'</button>').join("");
 const b=$("masterBody");
 if(k==="settings"){b.innerHTML='<form id="cfg" class="ss-form">'+Object.entries(master.settings).map(([x,v])=>field(x,v)).join("")+'<button class="btn btn-primary">Тохиргоо хадгалах</button></form>'; $("cfg").onsubmit=async e=>{e.preventDefault();try{await api("/api/settings",{method:"PUT",body:JSON.stringify(getRow(e.target))});await reloadMaster();note("Тохиргоо хадгалагдлаа");if(cur)await loadSchedule(cur.schedule.id)}catch(x){note(x.message,"err")}};return;}
 if(k==="backup"){b.innerHTML='<p>Өгөгдлийн сангийн нөөц файл. Нууц мэдээлэл агуулдаг тул нийтэд хуваалцахгүй.</p><button class="btn btn-primary" onclick="dl(\'/api/backup\',\'smartschedule_backup.db\')">Нөөц файл татах</button>';return;}
 if(k==="audit"){const rows=await api("/api/audit"); b.innerHTML=tableHtml(["id","user_id","action","detail","created_at"],rows);return;}
 if(k==="users"){const rows=await api("/api/users");b.innerHTML='<form id="uf" class="ss-form">'+["username","password","name","role","teacher_name","group_name"].map(x=>field(x)).join("")+'<button class="btn btn-primary">Хэрэглэгч нэмэх</button></form>'+tableHtml(["username","name","role","teacher_name","group_name"],rows);$("uf").onsubmit=async e=>{e.preventDefault();try{await api("/api/users",{method:"POST",body:JSON.stringify(getRow(e.target))});await showMaster(k);note("Хэрэглэгч нэмэгдлээ")}catch(x){note(x.message,"err")}};return;}
 b.innerHTML=masterForm(k)+tableHtml(specs[k].slice(1),master[k],true);bindMaster();
}
function bindMaster(){$("masterForm").onsubmit=async e=>{e.preventDefault();try{await api("/api/master/"+tabKind,{method:"POST",body:JSON.stringify(getRow(e.target))});await reloadMaster();await showMaster(tabKind);note("Бүртгэл хадгалагдлаа");if(cur)await loadSchedule(cur.schedule.id)}catch(x){note(x.message,"err");alert(x.message)}};}
function editMaster(i){$("masterForm").outerHTML=masterForm(tabKind,master[tabKind][i]);bindMaster();$("masterForm").scrollIntoView({behavior:"smooth",block:"center"});}
async function deleteMaster(i){if(!confirm("Бүртгэл устгах уу?"))return;const r=master[tabKind][i],keys=tabKind==="availability"?["teacher","day","period"]:tabKind==="curriculum"?["subject","grp","teacher"]:["name"];try{await api("/api/master/"+tabKind,{method:"DELETE",body:JSON.stringify(Object.fromEntries(keys.map(k=>[k,r[k]])))});await reloadMaster();await showMaster(tabKind)}catch(x){note(x.message,"err");alert(x.message)}}
async function newSchedule(){try{const r=await api("/api/schedules/new",{method:"POST",body:JSON.stringify({name:$("gname").value})});await refreshList(r.id);await showPage("schedule")}catch(e){note(e.message,"err")}}
async function restoreVersion(){if(!cur)return;try{const r=await api("/api/schedules/"+cur.schedule.id+"/restore",{method:"POST",body:JSON.stringify({name:$("gname").value})});await refreshList(r.id);note("Ноорог хуулбар үүслээ")}catch(e){note(e.message,"err")}}
function renderLoad(s){
 let rows=s.teachers||[];
 $("teacherLoad").innerHTML='<div class="ss-scroll"><table class="ss-table"><thead><tr><th>Багш</th><th>Долоо хоногийн пар</th><th>Минут</th><th>Да</th><th>Мя</th><th>Лх</th><th>Пү</th><th>Ба</th><th>Урт дараалал</th><th>Цонх</th><th>Ядралтын индекс</th></tr></thead><tbody>'+rows.map(r=>'<tr><td>'+esc(r.teacher)+'</td><td>'+r.weekly+' / '+r.max_week+'<div class="ss-meter"><i style="width:'+Math.min(100,r.weekly/r.max_week*100)+'%"></i></div></td><td>'+r.minutes+'</td>'+r.days.map(d=>'<td title="Дараалал '+d.consecutive+'; цонх '+d.windows+'; индекс '+d.fatigue+'">'+d.periods+'</td>').join("")+'<td>'+r.longest+'</td><td>'+r.windows+'</td><td class="'+(r.fatigue?"ss-warn":"")+'">'+r.fatigue+'</td></tr>').join("")+'</tbody></table></div>';
 $("groupWarnings").innerHTML=(s.group_warnings||[]).length?'<h3>Ангийн ачааллын анхааруулга</h3>'+tableHtml(["group","day","windows","lectures"],s.group_warnings):'<p class="ss-muted">Ангийн цонх, лекцийн босго хэтрээгүй.</p>';
}
async function loadNotices(){try{const n=await api("/api/notifications");$("notices").innerHTML=n.length?n.map(x=>'<div class="ss-notice">'+esc(x.message)+' <small>'+esc(x.created_at.replace("T"," ").slice(0,16))+' UTC</small> '+(!x.seen?'<button class="btn" onclick="readNotice('+x.id+')">Уншсан</button>':'✓')+'</div>').join(""):"Шинэ мэдэгдэл байхгүй."}catch(e){note(e.message,"err")}}
async function readNotice(id){await api("/api/notifications/"+id+"/read",{method:"POST"});await loadNotices()}

// ---- Init ----
{const t=new Date();mY=t.getFullYear();mM=t.getMonth();selD=ds(t)}
$("f_day").innerHTML=DAYS.map((d,i)=>`<option value="${i+1}">${d}</option>`).join("");
$("f_per").innerHTML=START.map((s,i)=>`<option value="${i+1}">${i+1}-р пар · ${s}</option>`).join("");
document.addEventListener("keydown",e=>{if(e.key==="Escape")closeEd()});

if(token)start();
