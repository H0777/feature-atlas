"""Offline, explicitly requested explorer. Embed structural data only, with a hashed script."""

import base64
import hashlib
import json
from pathlib import Path

import analyzers
import precision


def model(q):
    rows = []

    def add(a, b, kind, strength, line=None):
        rows.append([a, b, kind, strength, line])

    for fid in sorted(q.records):
        for item, ids in q._targets.get(fid, ()):
            add(":" + fid, item["file"], "binding", "high" if ids else "unknown", item.get("line"))
        for incoming in q.map["incoming"].get(fid, ()):
            add(":" + incoming, ":" + fid, "product", "product")
    for i, (a, b, rel, _) in enumerate(q.edges):
        if rel != "contains":
            proof = precision.evidence(q, i)
            add(a, b, rel, proof["strength"], next(iter(proof["call_lines"]), None))
    nodes = {
        ":" + k: dict(label=v["title"], kind="feature", status=v["status"], feature=k)
        for k, v in q.records.items()
    }
    for path, ids in q.files.items():
        nodes[path] = dict(
            file=path, label=path, kind="file", language=analyzers.BY_SUFFIX.get(Path(path).suffix, "other")
        )
        for uid in ids:
            n = q.nodes[uid]
            if n["kind"] != "file":
                nodes[uid] = dict(n, language=nodes[path]["language"])
                add(path, uid, "contains", "structural", n.get("line"))
    for targets in q._targets.values():
        for item, _ in targets:
            path = item["file"]
            nodes.setdefault(path, dict(file=path, label=path, kind="missing"))
    for row in rows:
        for i in (0, 1):
            if row[i] in q.nodes and q.nodes[row[i]]["kind"] == "file":
                row[i] = q.nodes[row[i]]["file"]
    return dict(nodes=nodes, edges=[r for r in rows if r[0] in nodes and r[1] in nodes])


CSS = r"""
*{box-sizing:border-box}body{margin:0;background:#f5f6f3;color:#152e33;font:15px/1.5 system-ui,sans-serif}
main{max-width:1200px;margin:auto;padding:24px 4% 60px}header,.row,nav,section{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
header{justify-content:space-between;border-bottom:1px solid #cad6d3;padding-bottom:16px}
.brand{font-size:20px;font-weight:730;letter-spacing:-.5px}b.logo{background:#153937;color:#9af0c4;padding:6px 10px;border-radius:9px;margin-inline-end:9px}
h1{font-size:clamp(24px,4vw,43px);letter-spacing:-.6px;line-height:1.2;margin:26px 0 6px;overflow-wrap:anywhere}
small,summary{color:#486463}nav{margin:24px 0 14px;border-bottom:1px solid #c5d4d1;gap:18px}
button,select,input{font:inherit;max-width:100%;border:1px solid #cbd8d5;color:inherit;background:white;padding:9px 13px;border-radius:8px}
button,select,summary{cursor:pointer}button:hover{border-color:#1a815e;background:#effbf5}button:focus-visible{outline:3px solid #53aa99}
nav button{background:none;border:0;border-radius:0;border-bottom:3px solid transparent;padding:9px 0}nav .active{border-color:#12745a;color:#126049;font-weight:700}
input{flex:1;min-width:160px}.panel{background:white;border:1px solid #d7e0dd;border-radius:14px;padding:18px;margin-top:18px}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:44px;align-items:center;min-height:240px;position:relative}
.grid svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.stack,.focus{position:relative}.stack button bdi{font-weight:600}
[dir=rtl] h1{letter-spacing:0}
.stack{display:grid;gap:8px;min-width:0}.stack button,.focus{text-align:start;overflow-wrap:anywhere;padding:13px}
.focus{background:#103e3d;color:white;border-radius:12px;box-shadow:0 6px 15px #15393718;position:relative}.focus small{color:#a6e4ce}
.focus strong{display:block;font-size:19px;margin:10px 0}small{display:block;font-size:13px}
code,pre{font:13px/1.6 ui-monospace,monospace;direction:ltr;unicode-bidi:isolate;overflow-wrap:anywhere;white-space:pre-wrap}
article{border-bottom:1px solid #e2eae7;padding:14px 3px;overflow-wrap:anywhere}article:last-child{border:0}
.high,.medium,.low,.product,.unknown,.structural{border-inline-start-width:4px}
.high{border-inline-start-color:#14825a}.medium{border-inline-start-color:#bd7909}.low{border-inline-start-color:#bb614e}.product{border-inline-start-color:#8262c2}
.unknown{border-inline-start-color:#ae3244}.notice{margin:18px 0;padding:10px 14px;border-inline-start:4px solid #ce8c2b;background:#fff7e5;font-size:14px}
.badge{background:#def1e9;border-radius:25px;padding:5px 12px;font-size:13px;color:#125c46}details{margin-top:18px}pre{max-height:410px;overflow:auto}
@media(max-width:680px){main{padding:15px}.grid svg{display:none}.grid{grid-template-columns:1fr}.panel{padding:12px}nav{gap:10px;font-size:14px}.row>*{flex:1 1 135px}.row input{flex:1 1 100%}}
"""
JS = r"""
const doc=JSON.parse(document.getElementById('payload').textContent);
const {nodes,edges}=doc.explorer, R=doc.result, lang=document.documentElement.lang;
const t=(en,ar)=>lang==='ar'?ar:en;
const $=id=>document.getElementById(id);
function el(parent,tag,text,cls){let x=document.createElement(tag);x.textContent=text??'';if(cls)x.className=cls;parent.appendChild(x);return x}
function button(p,text,fn,cls){const b=el(p,'button',text,cls);b.onclick=fn;return b}
const keys=Object.keys(nodes).filter(k=>nodes[k].kind!=='file'||nodes[k].file===k);
let focus=R.file||(':'+(R.product?.id||R.feature||R.direct_features?.[0]||''));
if(!nodes[focus])focus=keys[0];
let tab=0,page=0;
const title=k=>nodes[k]?.label||k;
const sub=k=>[nodes[k]?.feature||(nodes[k]?.file===title(k)?null:nodes[k]?.file),nodes[k]?.line,nodes[k]?.status].filter(Boolean).join(' · ');
const levels={high:t('High','مرتفع'),medium:t('Medium','متوسط'),low:t('Low','منخفض'),unknown:t('Unresolved','غير محسوم'),product:t('Product','منتج'),structural:t('Structure','بنية')};
const relations={binding:t('Mapped to','ربط'),product:t('Product link','ارتباط منتج'),calls:t('Calls','استدعاء'),contains:t('Contains','احتواء'),imports:t('Imports','استيراد')};
$('project').textContent=doc.map.project+'  /  '+doc.map.revision;
$('heading').textContent=R.file||R.product?.title||R.title||doc.map.project;
$('overview').textContent=[Object.keys(nodes).filter(k=>nodes[k].feature).length+t(' features',' ميزات'),doc.graph.files+t(' files',' ملفات'),edges.length+t(' links',' علاقة')].join('  ·  ');
$('query').placeholder=t('Search for a feature, file or symbol','ابحث عن ميزة أو ملف أو رمز');
for(const [key,label] of [['',t('All languages','كل اللغات')],...[...new Set(keys.map(k=>nodes[k].language).filter(Boolean))].sort().map(k=>[k,k])])el($('lang'),'option',label).value=key;
for(const [key,label] of [['',t('All evidence','جميع الأدلة')],...Object.entries(levels)])el($('level'),'option',label).value=key;
function select(k){focus=k;tab=0;page=0;$('query').value='';draw()}
function card(p,k,edge){
 const b=button(p,'',()=>select(k),edge?.[3]);
 el(b,'bdi',title(k));
 if(sub(k))el(b,'small',sub(k)).dir='auto';
 if(edge)el(b,'small',[relations[edge[2]]||edge[2],levels[edge[3]],edge[4]?'L'+edge[4]:''].filter(Boolean).join(' · '))
}
const tabs=[t('Explore','استكشاف'),t('Impact','الأثر'),t('Tests & coverage','الاختبارات والتغطية'),t('Gaps','الفجوات')];
tabs.forEach((v,i)=>button($('tabs'),v,()=>{tab=i;page=0;draw()}));
function connect(){
 const grid=document.querySelector('.grid');if(!grid)return;
 grid.querySelector('svg')?.remove();
 if(window.innerWidth<=680)return;
 const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg');
 svg.setAttribute('aria-hidden','true');grid.prepend(svg);
 const base=grid.getBoundingClientRect(),center=grid.querySelector('.focus').getBoundingClientRect();
 for(const b of grid.querySelectorAll('button')){
  const rect=b.getBoundingClientRect(),left=rect.x<center.x;
  const x=(left?rect.right:rect.left)-base.x,ex=(left?center.left:center.right)-base.x;
  const y=rect.top+rect.height/2-base.y,ey=center.top+center.height/2-base.y,mid=(x+ex)/2;
  const path=document.createElementNS(ns,'path');
  path.setAttribute('d','M'+x+' '+y+' C'+mid+' '+y+' '+mid+' '+ey+' '+ex+' '+ey);
  path.setAttribute('stroke',getComputedStyle(b).borderInlineStartColor);
  path.setAttribute('stroke-width','2');path.setAttribute('fill','none');svg.appendChild(path);
 }
}
window.addEventListener('resize',connect);
const kinds={file:'ملف',feature:'ميزة',type:'نوع',method:'دالة تابعة',callable:'دالة',missing:'ملف مفقود'};
function draw(){
 const box=$('view');box.replaceChildren();
 [...$('tabs').children].forEach((b,i)=>{b.className=tab===i?'active':'';b.setAttribute('aria-pressed',String(tab===i))});
 const q=$('query').value.trim().toLowerCase(), l=$('lang').value,level=$('level').value;
 $('filters').hidden=tab!==0;$('filters').style.display=tab===0?'flex':'none';
 function matches(k){return (!l||nodes[k]?.language===l)&&(!q||(title(k)+' '+sub(k)).toLowerCase().includes(q))}
 function article(title,detail,info){const a=el(box,'article');el(a,'strong',title);el(a,'div',detail);if(info)el(a,'small',info)}
 if(tab===0){
 const subset=edges.filter(e=>!level||level===e[3]);
 const active=new Set(subset.flatMap(e=>e.slice(0,2)));
 if(!focus){el(box,'p',t('No indexed symbols','لا توجد رموز مفهرسة'));return}
 if(!q){
 const grid=el(box,'div','','grid');
 function column(i){const col=el(grid,'div','','stack'),rows=subset.filter(e=>e[1-i]===focus&&matches(e[i]));
 el(col,'small',(i?t('Outgoing →','صادرة ←'):t('Incoming →','واردة ←'))+'  '+rows.length);
 rows.slice(0,8).forEach(e=>card(col,e[i],e));if(rows.length>8)el(col,'small',t('Showing the first 8','تظهر أول 8 نتائج'))}
 column(0);
 const center=el(grid,'div','','focus');const kind=nodes[focus].kind;el(center,'small',lang==='ar'&&Object.hasOwn(kinds,kind)?kinds[kind]:kind);
 el(center,'strong',title(focus)).dir='auto';if(sub(focus))el(center,'small',sub(focus)).dir='auto';column(1);connect()}
 let filtered=keys.filter(k=>matches(k)&&(!level||active.has(k)));
 const controls=el(box,'div','','row');el(controls,'strong',t('Directory','الفهرس')+' · '+filtered.length);
 if(page)button(controls,t('Previous','السابق'),()=>{page--;draw()});
 if((page+1)*12<filtered.length)button(controls,t('Next','التالي'),()=>{page++;draw()});
 let list=el(box,'div','','stack');filtered.slice(page*12,page*12+12).forEach(k=>card(list,k))
 }else if(tab===1){
 const impact=(r,label)=>{for(const row of r?.impact_paths||[])article(label+' '+row.feature,row.files.join(' → '),[levels[row.strength],...row.relations].filter(Boolean).join(' · '))};
 impact(R,'');
 for(const entry of R.entries||[]){article(entry.file||entry.change.path,entry.status||entry.change.status);impact(entry.before,t('Before','قبل'));impact(entry.after||entry.impact,t('After','بعد'))}
 for(const d of R.declarations||[])article(d.change,[d.before?.label,d.after?.label].filter(Boolean).join(' → '),d.after?.file||d.before?.file);
 for(const e of R.code_relations||[])article(e.source.label+' → '+e.target.label,e.relation,e.confidence)
 }else if(tab===2){
 for(const rec of R.test_plan?.recommendations||[]){const c=doc.coverage?.features[rec.feature];article(rec.feature,rec.action,c?.percent==null?t('Coverage unknown','التغطية مجهولة'):c.percent+'% · '+c.covered+'/'+c.measured)}
 for(const [p,v] of Object.entries(doc.coverage?.files||{}))article(p,v.percent+'%');
 for(const [id,v] of Object.entries(doc.coverage?.features||{}))if(v.unmeasured_files.length)article(id,t('Unmeasured files','ملفات بلا قياس'),v.unmeasured_files.join(', '))
 }else{
 const mapped=new Set(),broken=new Set();
 for(const [a,b,rel,strength] of edges)if(rel==='binding'){mapped.add(a);mapped.add(b);if(strength==='unknown')broken.add(a)}
 for(const [k,n] of Object.entries(nodes))if(n.feature&&(!mapped.has(k)||broken.has(k)))article(n.label,n.status,n.feature);
 const orphans=keys.filter(k=>nodes[k].kind==='file'&&!mapped.has(k));
 if(orphans.length)article(t('Files without a direct binding','ملفات بلا ربط مباشر')+' · '+orphans.length,orphans.slice(0,100).join(' · '));
 for(const issue of R.features||[])if(issue.issues?.length)article(issue.feature,issue.issues.join(' · '));
 for(const item of R.concerns||[])article(item,'')
 }
 if(!box.children.length)el(box,'p',t('No evidence in this report.','لا توجد أدلة في هذا التقرير.'))
}
for(const k of ['query','lang','level'])$(k).oninput=()=>{page=0;draw()};
$('details').textContent=t('Inspect report data','تفاصيل التقرير');
$('raw').textContent=JSON.stringify({...doc,explorer:undefined},null,2);
$('note').textContent=t('Static evidence only. Runtime behavior is unverified.','أدلة من التحليل الساكن. لم يُتحقق من سلوك التشغيل.');
for(const warning of doc.warnings||[])el($('warnings'),'small',warning);
draw();
"""


def ascii_script(text):
    # Every non-ASCII character in a page script sits inside a string literal or comment.
    units = text.encode("utf-16-be")
    codes = (int.from_bytes(units[i : i + 2], "big") for i in range(0, len(units), 2))
    return "".join(chr(c) if c < 128 else f"\\u{c:04x}" for c in codes)


def render(document, language="en"):
    # The page is pure ASCII on purpose. Windows PowerShell re-encodes redirected
    # output, which would change the script and make its CSP hash block it.
    data = (
        json.dumps(document, ensure_ascii=True, separators=(",", ":"))
        .replace("<", r"\u003c")
        .replace(">", r"\u003e")
        .replace("&", r"\u0026")
    )
    if len(data.encode()) > 16 << 20:
        raise ValueError("interactive report too large, narrow the scope")
    script = ascii_script(JS)
    sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    lang, direction = ("ar", "rtl") if language == "ar" else ("en", "ltr")
    page = f"""<!doctype html><html lang="{lang}" dir="{direction}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{sha}'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Feature Atlas · Explorer</title><style>{CSS}</style></head>
<body><main><header><div class="brand"><b class="logo">FA</b> Feature Atlas</div><code id="project"></code></header>
<h1 id="heading"></h1><span class="badge" id="overview"></span><nav id="tabs"></nav>
<div class="row" id="filters"><input id="query" type="search" aria-label="Search / بحث"><select aria-label="Language / اللغة" id="lang"></select><select aria-label="Evidence / الأدلة" id="level"></select></div>
<div class="panel" id="view"></div><aside class="notice" id="warnings"><div id="note"></div></aside>
<details><summary id="details"></summary><pre id="raw"></pre></details></main>
<script type="application/json" id="payload">{data}</script><script>{script}</script></body></html>"""
    # The script and data are ASCII already. Markup elsewhere takes character references.
    return page.encode("ascii", "xmlcharrefreplace").decode("ascii")
