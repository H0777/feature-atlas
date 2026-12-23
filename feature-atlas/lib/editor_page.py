"""Styles and script of the offline map editor. No network, storage or write access."""

CSS = r"""
*{box-sizing:border-box}
body{margin:0;height:100vh;height:100dvh;display:grid;grid-template-rows:auto auto auto minmax(0,1fr);background:#f5f6f3;color:#152e33;font:15px/1.5 system-ui,sans-serif}
header,#tools{display:flex;align-items:center;gap:10px;padding:10px 18px;background:white;border-bottom:1px solid #d7e0dd}
#tools{padding-block:8px;flex-wrap:wrap;background:#fbfcfa}
.brand{display:flex;align-items:center;gap:9px;font-size:17px;font-weight:700;white-space:nowrap}b.logo{background:#153937;color:#9af0c4;padding:4px 9px;border-radius:8px}
#project{color:#486463;font:13px/1.5 ui-monospace,monospace;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1}
button,select,input{font:inherit;max-width:100%;color:inherit;background:white;border:1px solid #c5d3d0;border-radius:8px;padding:7px 12px}
button,select{cursor:pointer}button:hover:not(:disabled){border-color:#1a815e;background:#effbf5}button:disabled{opacity:.45;cursor:default}
button:focus-visible,input:focus-visible,select:focus-visible,.node:focus-visible{outline:3px solid #53aa99;outline-offset:1px}
.primary{background:#12604c;border-color:#12604c;color:white;font-weight:600;white-space:nowrap}.primary:hover:not(:disabled){background:#0d4d3c}
#tools input{flex:1;min-width:150px;max-width:340px}#tools .gap{flex:1}[aria-pressed=true]{background:#def1e9;border-color:#12745a}
header{grid-row:1}#tools{grid-row:2}#notes{grid-row:3}main{grid-row:4}
#notes:empty{display:none}#notes{padding:8px 18px;background:#fff7e5;border-bottom:1px solid #ecd9ad;font-size:14px;max-height:96px;overflow:auto}
main{display:grid;grid-template-columns:minmax(0,1fr) 330px;min-height:0}
#canvas{position:relative;overflow:hidden;touch-action:none;cursor:grab;user-select:none;-webkit-user-select:none;background:#f5f6f3 radial-gradient(#d3dcd8 1.2px,transparent 1.3px) 0 0/24px 24px}
#canvas.busy{cursor:grabbing}#stage{position:absolute;inset:0 auto auto 0;width:0;height:0;transform-origin:0 0}
#wires{position:absolute;overflow:visible;width:1px;height:1px}
#wires path{fill:none;stroke:#8262c2;stroke-width:1.8}#wires .code{stroke:#5d7a78;stroke-dasharray:6 5}#wires .binding{stroke:#14825a;stroke-dasharray:2 5;stroke-linecap:round}
#wires .fresh{stroke-width:2.8}#wires .on{stroke:#c2571a;stroke-width:3}#wires .off{opacity:.25}#wires .hit{stroke:transparent;stroke-width:16;pointer-events:stroke;cursor:pointer}
#wires marker path{stroke:none;fill:#8262c2}#wires #m-on path{fill:#c2571a}#wires #m-code path{fill:#5d7a78}#wires #m-binding path{fill:#14825a}
.node{position:absolute;width:224px;height:84px;padding:10px 14px;background:white;border:1.5px solid #9fb5b0;border-radius:12px;cursor:pointer;box-shadow:0 2px 6px #15393712;display:flex;flex-direction:column;justify-content:center;gap:3px}
.node strong{font-size:15px;line-height:1.3;font-weight:600;overflow:hidden;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow-wrap:anywhere}
.node small{font-size:12px;line-height:1.4;color:#486463;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.node.source{border-inline-start:5px solid #14825a}.node.planned{border-style:dashed;border-color:#8262c2}
.node.anchor{background:#103e3d;border-color:#103e3d;color:white}.node.anchor small{color:#a6e4ce}
.node.file{background:#eef3f1;border-radius:4px;cursor:default}.node.file strong{font:600 13px/1.4 ui-monospace,monospace}
.node.dim{opacity:.28}.node.on{border-color:#c2571a;box-shadow:0 0 0 3px #c2571a33}.node.bad{border-color:#b3261e}.node.target{outline:3px solid #14825a;outline-offset:3px}
.node .tag{position:absolute;top:-11px;inset-inline-end:12px;padding:1px 9px;border-radius:20px;background:#c2571a;color:white;font-size:12px;line-height:1.5}.node .tag.bad{background:#b3261e}
.handle{position:absolute;right:-11px;top:50%;width:22px;height:22px;margin-top:-11px;border-radius:50%;background:#8262c2;border:3px solid white;box-shadow:0 0 0 1px #8262c2;cursor:crosshair;opacity:0}
[dir=rtl] .handle{right:auto;left:-11px}
.node:hover .handle,.node.on .handle,.node:focus .handle{opacity:1}@media(hover:none){.handle{opacity:1}}
#hint{position:absolute;inset-inline-start:14px;bottom:12px;margin:0;max-width:min(560px,90%);padding:5px 12px;border-radius:8px;background:#ffffffe0;color:#486463;font-size:13px;pointer-events:none}
#panel{overflow:auto;padding:18px;background:white;border-inline-start:1px solid #d7e0dd}
#panel h2,dialog h2{font-size:18px;line-height:1.4;margin:0 0 4px;overflow-wrap:anywhere}#panel h3,dialog h3{font-size:14px;margin:22px 0 6px;color:#486463;font-weight:600}
p{margin:6px 0}.soft{color:#486463;font-size:14px}.error{color:#a3211a;font-size:14px;margin:6px 0}
label{display:block;margin-top:14px;font-size:14px;color:#486463}label input,label select{display:block;width:100%;margin-top:4px;color:#152e33;font-size:15px}
code,pre,.mono{font:13px/1.6 ui-monospace,monospace;overflow-wrap:anywhere}
.list{list-style:none;margin:0;padding:0}.list li{display:flex;gap:6px;margin:5px 0;align-items:stretch}.list li>button:first-child{flex:1;text-align:start;overflow-wrap:anywhere;min-width:0}.list small{display:block;color:#486463;font-size:12px}
.list .x{padding:4px 11px}.danger{color:#a3211a;border-color:#dfb4b0;margin-top:18px}
dialog{width:min(680px,94vw);max-height:88vh;overflow:auto;border:0;border-radius:16px;padding:24px;color:inherit;box-shadow:0 20px 60px #15393755}dialog::backdrop{background:#15393766}
dialog ul.changes{padding:0;margin:12px 0;list-style:none}dialog .changes>li{padding:10px 0;border-bottom:1px solid #e2eae7;overflow-wrap:anywhere}
.changes small{margin:0 10px}
dialog pre{white-space:pre-wrap;background:#f0f4f2;border-radius:8px;padding:12px;margin:8px 0}.row{display:flex;gap:10px;flex-wrap:wrap;margin-top:16px}
#live{position:fixed;inset-inline:0;bottom:26px;width:fit-content;max-width:90vw;margin:auto;padding:9px 18px;border-radius:10px;background:#103e3d;color:white;opacity:0;pointer-events:none;transition:opacity .2s;z-index:9}#live.show{opacity:1}
@media(max-width:760px){main{grid-template-columns:minmax(0,1fr);grid-template-rows:minmax(0,1fr) 42%}#panel{border:0;border-top:1px solid #d7e0dd}header,#tools{padding-inline:12px;gap:7px}.brand span{display:none}#tools input{order:9;flex:1 1 100%;max-width:none}#hint{display:none}}
@media(prefers-reduced-motion:reduce){#live{transition:none}}
"""

JS = r"""
const $=id=>document.getElementById(id),M=JSON.parse($('payload').textContent);
const ar=document.documentElement.lang==='ar',t=(en,a)=>ar?a:en;
const W=224,H=84,FLOW=ar?-1:1,FAR=100000,NS='http://www.w3.org/2000/svg';
const base=new Map(Object.entries(M.features)),anchors=new Map(Object.entries(M.anchors)),missing=new Set(M.missing);
const known=k=>base.has(k)||anchors.has(k);
let feats=new Map([...base].map(([k,r])=>[k,structuredClone(r)]));
let pos=new Map(Object.entries(M.layout||{}).filter(([k])=>known(k))),moved=false;
let files=new Map(),sel=null,view={x:0,y:0,k:1},showCode=false,find='',past=[],future=[],typing='',exported='';

function el(parent,tag,text,cls){const x=document.createElement(tag);if(text!=null)x.textContent=text;if(cls)x.className=cls;parent.appendChild(x);return x}
function button(p,text,fn,cls){const b=el(p,'button',text,cls);b.type='button';b.onclick=fn;return b}
const isFile=k=>k[0]==='/',isAnchor=k=>k[0]==='@';
const label=k=>feats.get(k)?.title||anchors.get(k)||(isFile(k)?k.slice(k.lastIndexOf('/')+1):k);
const statusName=s=>s==='source'?t('Has source','لها مصدر'):t('Planned','مخطّطة');
const incoming=k=>[...feats.values()].filter(r=>r.links.includes(k)).map(r=>r.id);
const at=k=>isFile(k)?files.get(k):pos.get(k);
const clamp=n=>Math.round(Math.max(-FAR,Math.min(FAR,n)));
let timer;function say(text){const x=$('live');x.textContent=text;x.classList.add('show');clearTimeout(timer);timer=setTimeout(()=>x.classList.remove('show'),3200)}

/* Records, changes and the checks that would otherwise fail later in the CLI. */
function canon(r){const o={id:r.id,links:[...r.links].sort(),status:r.status,title:r.title.trim()};if(r.source)o.source=r.source;return o}
const same=(a,b)=>JSON.stringify(canon(a))===JSON.stringify(canon(b));
function changes(){const out=[];for(const [k,r] of feats){const b=base.get(k);if(!b||!same(b,r))out.push({before:b||null,after:canon(r)})}return out}
const goodPath=p=>!/[\\:`<>"\p{C}]/u.test(p)&&p.split('/').every(x=>x&&x[0]!=='.');
function problems(){
 const out=[],list=changes().map(c=>c.after),add=(r,en,a)=>out.push({id:r.id,text:t(en,a)});
 for(const r of list){
  if(!r.title)add(r,'The title is empty.','العنوان فارغ.');
  else if([...r.title].length>160)add(r,'The title is longer than 160 characters.','العنوان أطول من 160 حرفًا.');
  else if(/[<>`\p{C}]/u.test(r.title))add(r,'The title has a character the map rejects, such as < > or `.','في العنوان رمز لا تقبله الخريطة، مثل < أو > أو `.');
  if(!r.links.length)add(r,'Add at least one link.','أضف رابطًا واحدًا على الأقل.');
  if(r.status==='source'&&!r.source)add(r,'Add the source file path.','أضف مسار ملف المصدر.');
  else if(r.source&&!goodPath(r.source))add(r,'Use a source path relative to the project, such as src/file.py.','اكتب مسارًا نسبيًا داخل المشروع، مثل src/file.py.');
 }
 const ready=new Set([...base.keys(),...anchors.keys()]);let wait=list;
 for(;;){const go=wait.filter(r=>r.links.every(x=>ready.has(x)));if(!go.length)break;go.forEach(r=>ready.add(r.id));wait=wait.filter(r=>!go.includes(r))}
 for(const r of wait)add(r,'New features link to each other in a loop. Save one direction first.','ميزات جديدة مرتبطة ببعضها في حلقة. احفظ اتجاهًا واحدًا أولًا.');
 return out
}
const snap=()=>JSON.stringify([[...feats],[...pos],moved]);
function remember(before){past.push(before);if(past.length>200)past.shift();future=[]}
/* Repeated edits with the same key, such as typing a title, undo as one step. */
function commit(fn,key=''){if(!key||key!==typing)remember(snap());typing=key;fn();draw();if(!key)panel()}
function travel(from,to){
 if(!from.length)return;to.push(snap());const [f,p,m]=JSON.parse(from.pop());
 feats=new Map(f);pos=new Map(p);moved=m;typing='';
 if(sel&&!(sel.b?feats.get(sel.a)?.links.includes(sel.b):isFile(sel.id)||isAnchor(sel.id)||feats.has(sel.id)))sel=null;
 draw();panel()
}

/* Placement. A saved position always wins over the automatic one. */
function ids(){const used=new Set([...feats.values()].flatMap(r=>r.links));return [...feats.keys(),...[...anchors.keys()].filter(k=>used.has(k))]}
function arrange(list){
 const all=new Set(list),next=new Map(list.map(k=>[k,(feats.get(k)?.links||[]).filter(x=>all.has(x))])),near=new Map(list.map(k=>[k,[]]));
 for(const [a,bs] of next)for(const b of bs){near.get(a).push(b);near.get(b).push(a)}
 const depth=new Map(),open=new Set();
 const walk=k=>{if(depth.has(k))return depth.get(k);open.add(k);let d=0;for(const x of next.get(k))if(!open.has(x))d=Math.max(d,walk(x)+1);open.delete(k);depth.set(k,d);return d};
 list.forEach(walk);
 const top=Math.max(0,...depth.values()),layers=Array.from({length:top+1},()=>[]);
 for(const k of [...list].sort())layers[top-depth.get(k)].push(k);
 const rank=new Map(),number=l=>l.forEach((k,i)=>rank.set(k,i-(l.length-1)/2));layers.forEach(number);
 for(let pass=0;pass<8;pass++)for(const l of pass%2?layers:[...layers].reverse()){
  const score=new Map(l.map(k=>{const n=near.get(k);return [k,n.length?n.reduce((s,x)=>s+rank.get(x),0)/n.length:rank.get(k)]}));
  l.sort((a,b)=>score.get(a)-score.get(b));number(l)
 }
 const out=new Map();let x=0;
 for(const l of layers){
  for(let i=0;i<l.length;i+=10){const col=l.slice(i,i+10);col.forEach((k,j)=>out.set(k,[x*FLOW,Math.round((j-(col.length-1)/2)*(H+40))]));x+=W+48}
  x+=64
 }
 return out
}
function place(k){
 const near=[...(feats.get(k)?.links||[]),...incoming(k)].filter(x=>pos.has(x)).map(x=>pos.get(x)),xs=near.map(p=>p[0]);
 let x=0,y=0;
 if(near.length){x=isAnchor(k)===(FLOW>0)?Math.max(...xs)+W+112:Math.min(...xs)-W-112;y=near.reduce((s,p)=>s+p[1],0)/near.length}
 while([...pos.values()].some(p=>Math.abs(p[0]-x)<W+16&&Math.abs(p[1]-y)<H+16))y+=H+40;
 pos.set(k,[clamp(x),clamp(y)])
}
function ensure(){const list=ids(),lost=list.filter(k=>!pos.has(k));if(lost.length&&lost.length===list.length)pos=arrange(list);else lost.forEach(place)}
function placeFiles(){
 files=new Map();if(!showCode)return;
 const xs=new Map();
 for(const [id,rows] of Object.entries(M.code.targets))if(pos.has(id))for(const r of rows){const k='/'+r.file;xs.set(k,[...(xs.get(k)||[]),pos.get(id)[0]])}
 const mean=v=>v.reduce((a,b)=>a+b,0)/v.length,bottom=Math.max(...ids().map(k=>pos.get(k)[1]))+H+130;
 let x;[...xs].map(([k,v])=>[k,mean(v)]).sort((a,b)=>a[1]-b[1]).forEach(([k,m],i)=>{x=i%12?Math.max(m,x+W+36):m;files.set(k,[Math.round(x),bottom+Math.floor(i/12)*(H+110)])})
}

/* Drawing. */
function edges(){
 const out=[];
 for(const [a,r] of feats)for(const b of r.links)if(pos.has(b))out.push({a,b,kind:'link',fresh:!base.get(a)?.links.includes(b)});
 if(showCode){
  const seen=new Map();
  for(const [a,rows] of Object.entries(M.code.targets))if(feats.has(a))for(const f of new Set(rows.map(r=>'/'+r.file)))out.push({a,b:f,kind:'binding'});
  for(const [l,r,relation,count,strength] of M.code.links){const key=l+'\n'+r;if(!seen.has(key))out.push(seen.set(key,{a:'/'+l,b:'/'+r,kind:'code',notes:[]}).get(key));seen.get(key).notes.push(relation+' ×'+count+' · '+strength)}
 }
 return out.filter(e=>at(e.a)&&at(e.b))
}
function route(e,twin){
 const [ax,ay]=at(e.a),[bx,by]=at(e.b),dx=bx-ax,dy=by-ay,off=twin?14:0;
 if(e.kind==='code'&&Math.abs(dy)<H){const s=Math.sign(dx)||1,p=ax+W/2+s*20,q=bx+W/2-s*20,y=Math.max(ay,by)+H,d=Math.min(90,40+Math.abs(dx)/12);return `M${p} ${ay+H} C${p} ${y+d} ${q} ${y+d} ${q} ${by+H}`}
 if(Math.abs(dx)>=W+24){
  const s=Math.sign(dx),p=ax+(s>0?W:0),q=bx+(s>0?0:W),y1=ay+H/2+off*s,y2=by+H/2+off*s,m=Math.max(36,Math.abs(q-p)/2);
  return `M${p} ${y1} C${p+s*m} ${y1} ${q-s*m} ${y2} ${q} ${y2}`
 }
 const s=Math.sign(dy)||1,p=ay+(s>0?H:0),q=by+(s>0?0:H),x1=ax+W/2+off*s,x2=bx+W/2+off*s,m=Math.max(30,Math.abs(q-p)/2);
 return `M${x1} ${p} C${x1} ${p+s*m} ${x2} ${q-s*m} ${x2} ${q}`
}
function path(d,cls,marker){const p=document.createElementNS(NS,'path');p.setAttribute('d',d);p.setAttribute('class',cls);if(marker)p.setAttribute('marker-end','url(#m-'+marker+')');$('wires').appendChild(p);return p}
function wire(){
 const svg=$('wires');svg.replaceChildren();
 const defs=svg.appendChild(document.createElementNS(NS,'defs'));
 for(const k of ['link','on','code','binding']){
  const m=defs.appendChild(document.createElementNS(NS,'marker'));
  for(const [a,v] of Object.entries({id:'m-'+k,viewBox:'0 0 10 10',refX:9,refY:5,markerWidth:11,markerHeight:11,markerUnits:'userSpaceOnUse',orient:'auto'}))m.setAttribute(a,v);
  m.appendChild(document.createElementNS(NS,'path')).setAttribute('d','M0 0L10 5L0 10z')
 }
 const list=edges(),keys=new Set(list.map(e=>e.a+'\n'+e.b));
 for(const e of list){
  const d=route(e,keys.has(e.b+'\n'+e.a)),on=sel&&(sel.b?sel.a===e.a&&sel.b===e.b:sel.id===e.a||sel.id===e.b);
  path(d,[e.kind,e.fresh?'fresh':'',on?'on':sel?'off':''].join(' '),on?'on':e.kind);
  if(e.kind==='link'){const h=path(d,'hit');h.dataset.a=e.a;h.dataset.b=e.b}
 }
}
function node(k,bad){
 const r=feats.get(k),[x,y]=at(k),n=el($('nodes'),'div',null,'node '+(r?r.status:isAnchor(k)?'anchor':'file'));
 n.dataset.id=k;n.tabIndex=0;n.dir=ar&&!isFile(k)?'rtl':'ltr';n.setAttribute('role','button');n.style.transform=`translate(${x}px,${y}px)`;
 el(el(n,'strong'),'bdi',label(k));
 const key=r?k:isAnchor(k)?(k==='@project'?t('Whole project','المشروع كله'):k):k.slice(1),state=r?statusName(r.status):'';
 const meta=el(n,'small');el(meta,'bdi',key);if(state)meta.append(' · '+state);n.title=label(k)+'\n'+key+(state?' · '+state:'');
 const b=base.get(k),tag=bad.has(k)?t('Needs a fix','تحتاج تصحيحًا'):missing.has(k)?t('File missing','ملف مفقود'):!r?'':!b?t('New','جديدة'):same(b,r)?'':t('Edited','معدّلة');
 if(tag)el(n,'span',tag,'tag'+(bad.has(k)||missing.has(k)?' bad':'')).dir='auto';
 if(bad.has(k))n.classList.add('bad');
 if(sel?.id===k)n.classList.add('on');
 if(find&&!(k+' '+label(k)).toLowerCase().includes(find))n.classList.add('dim');
 if(r)el(n,'span',null,'handle').title=t('Drag to another box to link','اسحب إلى مربع آخر لإنشاء رابط')
}
function draw(){
 ensure();placeFiles();
 const focus=document.activeElement?.dataset?.id,bad=new Set(problems().map(p=>p.id));
 $('nodes').replaceChildren();for(const k of [...ids(),...files.keys()])node(k,bad);
 wire();
 if(focus)[...$('nodes').children].find(n=>n.dataset.id===focus)?.focus({preventScroll:true});
 const n=changes().length+(moved?1:0);
 $('review').textContent=t('Review and save','مراجعة وحفظ')+(n?' · '+n:'');$('review').disabled=!n;
 $('undo').disabled=!past.length;$('redo').disabled=!future.length
}
let touched=false;
function look(){$('stage').style.transform=`translate(${view.x}px,${view.y}px) scale(${view.k})`;const c=$('canvas').style,g=24*view.k*(view.k<.5?2:1);c.backgroundSize=g+'px '+g+'px';c.backgroundPosition=view.x+'px '+view.y+'px'}
function zoom(f,cx,cy){touched=true;const c=$('canvas');cx??=c.clientWidth/2;cy??=c.clientHeight/2;const k=Math.max(.15,Math.min(2,view.k*f)),q=k/view.k;view={x:cx-(cx-view.x)*q,y:cy-(cy-view.y)*q,k};look()}
function fit(){
 const c=$('canvas'),p=[...ids(),...files.keys()].map(at);if(!p.length)return;
 const xs=p.map(a=>a[0]),ys=p.map(a=>a[1]),x=Math.min(...xs),y=Math.min(...ys),w=Math.max(...xs)+W-x,h=Math.max(...ys)+H-y;
 const k=Math.max(.15,Math.min(1.1,(c.clientWidth-70)/w,(c.clientHeight-90)/h));view={k,x:(c.clientWidth-w*k)/2-x*k,y:(c.clientHeight-h*k)/2-y*k};touched=false;look()
}
function select(s){sel=s;typing='';draw();panel()}
function go(k){const p=at(k);if(!p)return;const c=$('canvas');touched=true;view.k=Math.max(view.k,.7);view.x=c.clientWidth/2-(p[0]+W/2)*view.k;view.y=c.clientHeight/2-(p[1]+H/2)*view.k;look();select({id:k})}

/* Edits. */
function link(a,b){
 const r=feats.get(a);if(!r||isFile(b))return;
 if(a===b)return say(t('A feature cannot link to itself.','لا يمكن ربط الميزة بنفسها.'));
 if(r.links.includes(b))return say(t('These are already linked.','هذا الرابط موجود.'));
 /* A new feature starts on @project only because a record needs one link. */
 const placeholder=!base.has(a)&&r.links.length===1&&r.links[0]==='@project';
 commit(()=>{if(placeholder)r.links=[];r.links.push(b)});
 if(placeholder)say(t('Replaced the whole-project link.','استُبدل رابط المشروع كله بالرابط الجديد.'))
}
const unlink=(a,b)=>commit(()=>{const r=feats.get(a);r.links=r.links.filter(x=>x!==b);if(sel?.b)sel={id:a}});
function add(x,y){
 let n=1;while(feats.has('feature-'+n))n++;const k='feature-'+n;
 commit(()=>{
  feats.set(k,{id:k,title:t('New feature','ميزة جديدة'),links:['@project'],status:'planned'});
  if(x!=null)pos.set(k,[clamp(x-W/2),clamp(y-H/2)]);
  if(M.layout)moved=true;sel={id:k}
 });
 if(x==null)go(k);const i=$('title');i.focus();i.select()
}
function drop(k){commit(()=>{feats.delete(k);pos.delete(k);for(const r of feats.values())r.links=r.links.filter(x=>x!==k);sel=null})}
function rename(from,to){
 if(from===to)return true;if(!ID.test(to)||feats.has(to))return false;
 commit(()=>{feats=new Map([...feats].map(([k,r])=>[k===from?to:k,{...r,id:r.id===from?to:r.id,links:r.links.map(x=>x===from?to:x)}]));pos.set(to,pos.get(from));pos.delete(from);sel={id:to}},'id');typing='';return true
}
const ID=/^[A-Za-z][A-Za-z0-9_.-]{0,79}$/,slug=s=>s.trim().toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^[^a-z]+|-+$/g,'').slice(0,60);

/* Side panel. Everything possible by dragging is also possible here by keyboard. */
function field(p,text,control,help){const l=el(p,'label',text);l.appendChild(control);if(help)el(p,'p',help,'soft');return control}
function rows(p,title,list,remove){
 el(p,'h3',title+' · '+list.length);const u=el(p,'ul',null,'list');
 for(const k of list){const li=el(u,'li'),b=button(li,'',()=>go(k));el(b,'bdi',label(k));el(b,'small',k).dir='ltr';if(remove)button(li,'×',()=>remove(k),'x').setAttribute('aria-label',t('Remove link to ','إزالة الرابط إلى ')+label(k))}
 return u
}
function featurePanel(p){
 const r=()=>feats.get(sel.id),fresh=!base.has(sel.id),b=base.get(sel.id);
 el(p,'h2',fresh?t('New feature','ميزة جديدة'):t('Feature','ميزة'));if(!fresh)el(p,'p',sel.id,'mono').dir='ltr';
 const err=el(p,'div');const check=()=>{err.replaceChildren();for(const x of problems())if(x.id===sel?.id)el(err,'p',x.text,'error')};
 const title=field(p,t('Title','العنوان'),document.createElement('input'));title.id='title';title.dir='auto';title.maxLength=200;title.value=r().title;
 title.oninput=()=>{commit(()=>{r().title=title.value},'title');check()};
 title.onblur=()=>{typing=''};
 if(fresh){
  const id=field(p,t('ID','المعرّف'),document.createElement('input'),t('Permanent after saving. Use letters, digits, dots, dashes or underscores.','ثابت بعد الحفظ. استخدم حروفًا إنجليزية وأرقامًا ونقطة أو شرطة.'));
  id.dir='ltr';id.className='mono';id.value=sel.id;
  id.onchange=()=>{if(!rename(sel.id,id.value.trim())){say(t('That ID is invalid or already used.','هذا المعرّف غير صالح أو مستخدم.'));id.value=sel.id}check()};
  title.onchange=()=>{const s=slug(title.value);if(/^feature-\d+$/.test(sel.id)&&ID.test(s)&&rename(sel.id,s)){id.value=s;check()}}
 }
 const status=field(p,t('Status','الحالة'),document.createElement('select'));
 for(const s of ['planned','source'])el(status,'option',statusName(s)).value=s;status.value=r().status;
 status.onchange=()=>commit(()=>{r().status=status.value});
 if(r().status==='source'||r().source){
  const s=field(p,t('Source file','ملف المصدر'),document.createElement('input'));s.dir='ltr';s.className='mono';s.value=r().source||'';s.placeholder='src/file.py';s.setAttribute('list','files');
  s.oninput=()=>{commit(()=>{const v=s.value.trim();if(v)r().source=v;else delete r().source},'source');check()};s.onblur=()=>{typing=''}
 }
 rows(p,t('Links to','مرتبطة بـ'),r().links,x=>unlink(sel.id,x));
 const more=document.createElement('select');el(more,'option',t('Choose a feature…','اختر ميزة…')).value='';
 for(const [name,list] of [[t('Features','الميزات'),[...feats.keys()]],[t('Baseline','عناصر أساسية'),[...anchors.keys()]]]){const g=el(more,'optgroup');g.label=name;for(const k of list.filter(k=>k!==sel.id&&!r().links.includes(k)))el(g,'option',label(k)+' ('+k+')').value=k}
 field(p,t('Add a link','إضافة رابط'),more).onchange=()=>{if(more.value)link(sel.id,more.value)};
 rows(p,t('Linked from','تشير إليها'),incoming(sel.id));
 const code=M.code?.targets[sel.id];
 if(code){el(p,'h3',t('Code, read only','الكود، للقراءة فقط'));for(const c of code)el(p,'p',c.file+(c.line?':'+c.line:'')+(c.label?'  '+c.label:'')+(c.found?'':t('  · not found in scope','  · غير موجود في النطاق')),'mono').dir='ltr'}
 if(fresh)button(p,t('Remove this new feature','إزالة الميزة الجديدة'),()=>drop(sel.id),'danger');
 else if(!same(b,r()))button(p,t('Discard edits to this feature','إلغاء تعديلات هذه الميزة'),()=>commit(()=>feats.set(sel.id,structuredClone(b))),'danger');
 check()
}
function panel(){
 const p=$('panel');p.replaceChildren();p.scrollTop=0;
 if(sel?.b){
  el(p,'h2',t('Link','رابط'));el(p,'p',t('From','من'),'soft');button(p,label(sel.a),()=>go(sel.a));el(p,'p',t('To','إلى'),'soft');button(p,label(sel.b),()=>go(sel.b));
  el(p,'p');return void button(p,t('Remove link','إزالة الرابط'),()=>unlink(sel.a,sel.b),'danger')
 }
 if(sel&&feats.has(sel.id))return featurePanel(p);
 if(sel){
  const f=isFile(sel.id);el(p,'h2',label(sel.id)).dir='auto';el(p,'p',f?sel.id.slice(1):sel.id,'mono').dir='ltr';
  el(p,'p',f?t('Found by code analysis. Edit the code to change it.','مستخرج من تحليل الكود. لتغييره عدّل الكود نفسه.'):t('Comes from the document around the map. Features can link to it.','عنصر من المستند المحيط بالخريطة. يمكن ربط الميزات به.'),'soft');
  if(!f)return void rows(p,t('Linked from','تشير إليه'),incoming(sel.id));
  rows(p,t('Features','الميزات'),Object.entries(M.code.targets).filter(([k,v])=>feats.has(k)&&v.some(x=>'/'+x.file===sel.id)).map(x=>x[0]));
  el(p,'h3',t('Code links','علاقات الكود'));for(const e of edges())if(e.kind==='code'&&(e.a===sel.id||e.b===sel.id)){el(p,'p',e.a.slice(1)+' → '+e.b.slice(1),'mono').dir='ltr';el(p,'p',e.notes.join('، '),'soft').dir='ltr'}
  return
 }
 el(p,'h2',t('Map contents','محتوى الخريطة'));
 el(p,'p',t('Select a box to edit it. Drag its purple dot to another box to link them. Double-click an empty spot to add a feature.','اختر مربعًا لتعديله. اسحب نقطته البنفسجية إلى مربع آخر لربطهما. انقر مرتين على مساحة فارغة لإضافة ميزة.'),'soft');
 rows(p,t('Features','الميزات'),[...feats.keys()].filter(k=>(k+' '+label(k)).toLowerCase().includes(find)))
}

/* Review and export. */
const output=()=>JSON.stringify({version:1,kind:'feature-atlas-map-changes',project:M.project,base:{revision:M.revision,map_digest:M.map_digest},records:changes(),layout:moved?{nodes:Object.fromEntries(ids().map(k=>[k,pos.get(k)]))}:null},null,1)+'\n';
const quote=s=>/^[\w.\/@-]+$/.test(s)?s:"'"+s.replaceAll("'","'\\''")+"'";
function summary(li,{before:b,after:r}){
 const h=el(li,'strong',(b?t('Edited: ','تعديل: '):t('New: ','جديدة: ')));el(h,'bdi',r.title||r.id);el(li,'small',r.id,'mono soft').dir='ltr';
 const line=(name,x,y)=>{const d=el(li,'div',name+': ');if(x!=null){el(d,'bdi',x);d.append(ar?' ← ':' → ')}el(d,'bdi',y??t('none','بلا'))};
 if(b&&b.title!==r.title)line(t('Title','العنوان'),b.title,r.title);
 if(b?.status!==r.status)line(t('Status','الحالة'),b&&statusName(b.status),statusName(r.status));
 if(b?.source!==r.source)line(t('Source','المصدر'),b?.source,r.source);
 for(const x of r.links)if(!b?.links.includes(x))line(t('Link added','رابط جديد'),null,label(x));
 for(const x of b?.links||[])if(!r.links.includes(x))line(t('Link removed','رابط محذوف'),null,label(x))
}
function review(){
 const d=$('dialog'),list=changes(),bad=problems(),name=M.project+'-map-changes.json';d.replaceChildren();
 el(d,'h2',t('Review your changes','راجع تغييراتك'));el(d,'p',t('Nothing in the project has changed yet.','لم يتغيّر شيء في المشروع بعد.'),'soft');
 if(bad.length){el(d,'h3',t('Fix these first','صحّح هذه أولًا'));const u=el(d,'ul',null,'list');for(const x of bad){const b=button(el(u,'li'),'',()=>{d.close();go(x.id)});el(b,'bdi',label(x.id)||x.id);el(b,'small',x.text)}}
 const u=el(d,'ul',null,'changes');list.forEach(c=>summary(el(u,'li'),c));if(moved)el(u,'li',t('Box positions, kept in feature-atlas-layout.json','أماكن المربعات، وتُحفظ في feature-atlas-layout.json'));
 if(!bad.length){
  const keep=()=>{exported=state()};
  const claims=list.some(({before:b,after:r})=>r.status==='source'&&(b?.status!=='source'||b.source!==r.source));
  const cmd='feature-atlas apply-changes --root "$PWD" --project '+quote(M.project)+' --map '+quote(M.map)+(claims?' --scope SOURCE_FOLDER':'')+' --input - < ~/Downloads/'+quote(name);
  const row=el(d,'div',null,'row');
  button(row,t('Download changes file','تنزيل ملف التغييرات'),()=>{const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([output()],{type:'application/json'}));a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),9e3);keep();say(t('Changes file created.','أُنشئ ملف التغييرات.'))},'primary');
  button(row,t('Copy contents','نسخ المحتوى'),()=>copy(d,output(),keep));
  el(d,'h3',t('Then save it to the map','ثم احفظه في الخريطة'));
  el(d,'p',t('Give the file to your agent: “Preview these Feature Atlas changes, then save them after I approve.” Or run the preview yourself from the project folder:','أعطِ الملف لمساعدك واكتب: «اعرض معاينة تغييرات Feature Atlas هذه، ثم احفظها بعد موافقتي». أو شغّل المعاينة بنفسك من مجلد المشروع:'));
  el(d,'pre',cmd).dir='ltr';
  if(claims)el(d,'p',t('Replace SOURCE_FOLDER with the folder that holds the new source files.','ضع مكان SOURCE_FOLDER المجلد الذي يحتوي ملفات المصدر الجديدة.'),'soft');
  el(d,'p',t('After saving, open a new editor. This page shows revision ','بعد الحفظ افتح محررًا جديدًا، فهذه الصفحة تعرض المراجعة ')+M.revision+'.','soft')
 }
 button(el(d,'div',null,'row'),t('Back to the map','العودة إلى الخريطة'),()=>d.close());d.showModal()
}
function copy(d,text,done){
 const ok=()=>{done();say(t('Copied.','تم النسخ.'))};
 const old=()=>{const a=el(d,'textarea',text);a.select();const good=document.execCommand('copy');a.remove();good?ok():say(t('Copying is blocked here. Download the file instead.','النسخ غير متاح هنا. نزّل الملف بدلًا منه.'))};
 navigator.clipboard?navigator.clipboard.writeText(text).then(ok,old):old()
}
const state=()=>JSON.stringify([changes(),moved&&[...pos]]);
addEventListener('beforeunload',e=>{if((changes().length||moved)&&exported!==state())e.preventDefault()});

/* Pointer and keyboard. */
const canvas=$('canvas');let act=null;
const local=e=>{const b=canvas.getBoundingClientRect();return [(e.clientX-b.left-view.x)/view.k,(e.clientY-b.top-view.y)/view.k]};
const under=e=>document.elementFromPoint(e.clientX,e.clientY)?.closest?.('.node');
canvas.onpointerdown=e=>{
 if(e.button||act)return;
 const n=e.target.closest('.node'),k=n?.dataset.id,[x,y]=local(e);
 if(e.target.closest('.handle'))act={type:'link',a:k};
 else if(n)act={type:'node',k,n,x,y,from:at(k),before:snap()};
 else if(e.target.dataset?.a)act={type:'edge',a:e.target.dataset.a,b:e.target.dataset.b};
 else act={type:'pan',cx:e.clientX,cy:e.clientY,vx:view.x,vy:view.y};
 canvas.setPointerCapture(e.pointerId)
};
canvas.onpointermove=e=>{
 if(!act)return;const [x,y]=local(e);
 if(act.type==='pan'){const dx=e.clientX-act.cx,dy=e.clientY-act.cy;if(act.live||Math.hypot(dx,dy)>3){touched=act.live=true;canvas.classList.add('busy');view.x=act.vx+dx;view.y=act.vy+dy;look()}}
 else if(act.type==='node'&&!isFile(act.k)){
  const dx=x-act.x,dy=y-act.y;if(!act.live&&Math.hypot(dx,dy)*view.k<=3)return;
  if(!act.live){act.live=true;remember(act.before);moved=true}
  const p=[clamp(act.from[0]+dx),clamp(act.from[1]+dy)];pos.set(act.k,p);act.n.style.transform=`translate(${p[0]}px,${p[1]}px)`;wire()
 }else if(act.type==='link'){
  const p=pos.get(act.a),n=under(e),ok=n&&n.dataset.id!==act.a&&!isFile(n.dataset.id);act.b=ok?n.dataset.id:null;
  for(const o of $('nodes').children)o.classList.toggle('target',o===n&&!!ok);
  wire();path(`M${p[0]+(ar?0:W)} ${p[1]+H/2} L${x} ${y}`,'fresh','link')
 }
};
canvas.onpointerup=()=>{
 const a=act;act=null;canvas.classList.remove('busy');if(!a)return;
 if(a.type==='pan')a.live||select(null);
 else if(a.type==='edge')select({a:a.a,b:a.b});
 else if(a.type==='link'){if(a.b)link(a.a,a.b);draw()}
 else select({id:a.k})
};
canvas.onpointercancel=()=>{act=null;canvas.classList.remove('busy');draw()};
canvas.ondblclick=e=>{const n=document.elementFromPoint(e.clientX,e.clientY);if(!n?.closest('.node')&&!n?.dataset?.a)add(...local(e))};
canvas.addEventListener('wheel',e=>{e.preventDefault();if(e.ctrlKey||e.metaKey){const b=canvas.getBoundingClientRect();zoom(Math.exp(-e.deltaY*.01),e.clientX-b.left,e.clientY-b.top)}else{touched=true;view.x-=e.deltaX;view.y-=e.deltaY;look()}},{passive:false});
addEventListener('keydown',e=>{
 if($('dialog').open||e.target.closest?.('input,select,textarea'))return;
 const mod=e.ctrlKey||e.metaKey,key=e.key.toLowerCase(),k=e.target.dataset?.id;
 if(mod&&(key==='z'||key==='y')){e.preventDefault();return key==='y'||e.shiftKey?travel(future,past):travel(past,future)}
 if(mod)return;
 if(key==='escape')return select(null);
 if((key==='delete'||key==='backspace')&&sel){if(sel.b)unlink(sel.a,sel.b);else if(feats.has(sel.id)&&!base.has(sel.id))drop(sel.id);else if(feats.has(sel.id))say(t('Saved features cannot be deleted in this version.','حذف الميزات المحفوظة غير متاح في هذه النسخة.'));return}
 if(!k)return;
 if(key==='enter'||key===' '){e.preventDefault();return select({id:k})}
 const step={arrowleft:[-1,0],arrowright:[1,0],arrowup:[0,-1],arrowdown:[0,1]}[key];
 if(step&&!isFile(k)){e.preventDefault();const s=e.shiftKey?60:12,p=pos.get(k);commit(()=>{pos.set(k,[clamp(p[0]+step[0]*s),clamp(p[1]+step[1]*s)]);moved=true},'move '+k)}
});

/* Start. */
const tools=$('tools');tools.setAttribute('aria-label',t('Map tools','أدوات الخريطة'));
button(tools,t('+ Feature','+ ميزة'),()=>add());
button(tools,t('Undo','تراجع'),()=>travel(past,future)).id='undo';
button(tools,t('Redo','إعادة'),()=>travel(future,past)).id='redo';
button(tools,t('Tidy up','ترتيب تلقائي'),()=>{commit(()=>{pos=arrange(ids());moved=true});fit()});
button(tools,t('Fit','إظهار الكل'),fit);
button(tools,'−',()=>zoom(1/1.25)).setAttribute('aria-label',t('Zoom out','تصغير'));
button(tools,'+',()=>zoom(1.25)).setAttribute('aria-label',t('Zoom in','تكبير'));
if(M.code){const b=button(tools,t('Show code','إظهار الكود'),()=>{showCode=!showCode;if(!showCode&&sel&&isFile(sel.id??sel.a))sel=null;b.setAttribute('aria-pressed',String(showCode));draw();panel();fit()});b.setAttribute('aria-pressed','false')}
el(tools,'span',null,'gap');
const search=el(tools,'input');search.type='search';search.placeholder=t('Search features','ابحث عن ميزة');search.setAttribute('aria-label',search.placeholder);
search.oninput=()=>{find=search.value.trim().toLowerCase();draw();if(!sel)panel()};
search.onkeydown=e=>{if(e.key==='Enter'){const k=ids().find(k=>(k+' '+label(k)).toLowerCase().includes(find));if(k)go(k)}};
$('project').textContent=M.project+' · '+M.map+' · '+t('revision ','مراجعة ')+M.revision;
$('review').onclick=review;$('canvas').setAttribute('aria-label',t('Feature map','خريطة الميزات'));$('canvas').setAttribute('role','group');
$('hint').textContent=t('Scroll to move, pinch or Ctrl+scroll to zoom. An arrow points to what a feature depends on or relates to.','مرّر للتحريك، واستخدم Ctrl مع التمرير للتكبير. يشير السهم إلى ما ترتبط به الميزة.');
for(const w of M.warnings)el($('notes'),'div',w).dir='auto';
if(missing.size)el($('notes'),'div',t('Some source files are missing. Saving is refused until they are fixed with repair: ','ملفات مصدر مفقودة. سيُرفض الحفظ حتى تُصلح بالأمر repair: ')+[...missing].join(', '));
for(const f of M.files.slice(0,2000))el($('files'),'option').value=f;
draw();panel();fit();
let size=[canvas.clientWidth,canvas.clientHeight];
new ResizeObserver(()=>{
 const next=[canvas.clientWidth,canvas.clientHeight];if(next[0]===size[0]&&next[1]===size[1])return;
 if(touched){view.x+=(next[0]-size[0])/2;view.y+=(next[1]-size[1])/2;look()}else fit();
 size=next
}).observe(canvas);
"""
