"use strict";
const $=(s,p=document)=>p.querySelector(s);
const $$=(s,p=document)=>Array.from(p.querySelectorAll(s));
const token=location.hash.slice(1);
let lang="zh-CN", messages={}, state=null, generation=-1, seq=0, hydrated=false, currentTheme="light";
let busy=false, inputChain=Promise.resolve(), lastRows="", lastLocale="", sessionPage=0;
const SESSION_PAGE_SIZE=2;
const tr=(k,...args)=>(messages[k]||k).replace(/\{(\d+)\}/g,(_,n)=>String(args[Number(n)]??""));
function icon(el,name){if(el && window.ICONS[name])el.innerHTML=window.ICONS[name]}
function paintIcons(){ $$("[data-icon]").forEach(e=>icon(e,e.dataset.icon)) }
function translate(){document.documentElement.lang=lang;$$("[data-t]").forEach(e=>e.textContent=tr(e.dataset.t));$$("[data-title]").forEach(e=>{e.title=tr(e.dataset.title);e.setAttribute("aria-label",tr(e.dataset.title))})}
async function api(path,body){
  if(!token)throw new Error("Missing local session token");
  const r=await fetch("/api/"+path,{method:body?"POST":"GET",headers:{"X-ColabAPI-Token":token,...(body?{"Content-Type":"application/json"}:{})},body:body?JSON.stringify(body):undefined,cache:"no-store"});
  const j=await r.json();if(!r.ok)throw new Error(j.error||"Request failed");return j
}
const send=(action,fields={})=>api("action",{action,...fields});
function toast(msg){const e=$("#toast");e.textContent=msg;e.hidden=false;clearTimeout(toast.timeout);toast.timeout=setTimeout(()=>e.hidden=true,5000)}
async function act(name,fields={}){
 try{await send(name,fields);if(name==="quit"){toast(tr("Window closed"));return}await reload()}
 catch(e){toast(tr(e.message))}
}
async function confirmAction(text){
  const d=$("#confirm-dialog");$("#confirm-text").textContent=text;
  if(!d.showModal)return window.confirm(text);
  return new Promise(resolve=>{ d.returnValue="cancel";d.addEventListener("close",()=>resolve(d.returnValue==="ok"),{once:true});d.showModal() })
}
let term,fit;
function welcome(){
  if(!term)return;
  term.writeln("\x1b[38;2;104;217;226mColabAPI Studio\x1b[0m");
  term.writeln(tr("Your cloud workspace is ready."));
  term.writeln("");
  term.writeln("  \x1b[38;2;104;217;226mCtrl+N\x1b[0m  "+tr("New runtime"));
  term.writeln("  \x1b[38;2;104;217;226mCtrl+S\x1b[0m  "+tr("Open shell"));
  term.writeln("  \x1b[38;2;104;217;226mCtrl+K\x1b[0m  "+tr("Release runtime"));
  term.writeln("");
  term.writeln(tr("Select a session to view telemetry or open its shell."));
  if(state?.demo)term.writeln("\x1b[38;2;240;187;110m"+tr("DEMO · sample data")+"\x1b[0m");
}
function bootTerminal(){
 if(!window.Terminal){$("#terminal").textContent="xterm.js unavailable";return}
 term=new Terminal({fontSize:13,fontFamily:"'JetBrains Mono','Noto Sans Mono CJK SC','Consolas','DejaVu Sans Mono',monospace",cursorBlink:true,scrollback:3000,theme:{background:"#121B2A",foreground:"#D6E0EF",cursor:"#64D9E2",selectionBackground:"#287B9666",black:"#27364B",brightBlack:"#8093AD",blue:"#8AB8FF",green:"#79DAB4",yellow:"#F1CC8B",red:"#F28B9E"}});
 fit=new FitAddon.FitAddon();term.loadAddon(fit);term.open($("#terminal"));
 const resize=()=>{try{fit.fit();if(state&&!state.demo)send("resize",{cols:term.cols,rows:term.rows}).catch(()=>{})}catch{}};
 new ResizeObserver(resize).observe($("#terminal"));requestAnimationFrame(resize);
 term.onData(text=>{if(!state||state.demo||!state.attached)return;const g=generation;inputChain=inputChain.then(()=>send("input",{text,generation:g})).catch(e=>toast(e.message))});
}
function themePaint(theme){currentTheme=theme;document.documentElement.dataset.theme=theme;icon($("#theme .icon"),theme==="dark"?"sun":"moon");$("#theme").title=tr(theme==="dark"?"Light mode":"Dark mode");$("#theme").setAttribute("aria-label",$("#theme").title)}
async function changeTheme(){const next=currentTheme==="light"?"dark":"light";themePaint(next);await act("theme",{theme:next})}
function pct(n){return n==null||!Number.isFinite(Number(n))?null:Math.max(0,Math.min(100,Number(n)))}
function metricData(st){
 if(!st)return {cpu:[null,""],ram:[null,""],gpu:[null,""],vram:[null,""]};
 const g=st.gpus?.[0],gig=v=>(Number(v)/1024).toFixed(1);
 return {cpu:[pct(st.cpu),tr("Processor load")],ram:[st.mem_total?pct(st.mem_used/st.mem_total*100):null,st.mem_total?gig(st.mem_used)+" / "+gig(st.mem_total)+" GiB":""],gpu:[g?pct(g.util):null,g?(g.name+" · "+g.temp+"°C"):tr("no GPU")],vram:[g?.mem_total?pct(g.mem_used/g.mem_total*100):null,g?.mem_total?gig(g.mem_used)+" / "+gig(g.mem_total)+" GiB":tr("CPU-only runtime")]};
}
const ns="http://www.w3.org/2000/svg";
function drawChart(svg,values,key){
 svg.replaceChildren();const valid=(values||[]).filter(v=>Number.isFinite(Number(v))).map(Number);
 if(valid.length<2){const p=document.createElementNS(ns,"path");p.setAttribute("d","M0 36 L200 36");p.setAttribute("stroke","var(--border)");p.setAttribute("fill","none");svg.append(p);return}
 const min=Math.max(0,Math.min(...valid)-10),max=Math.min(100,Math.max(...valid)+12);const rng=Math.max(max-min,10);
 const pts=valid.map((v,i)=>[200*i/(valid.length-1),38-(v-min)/rng*31]);
 let d="M"+pts[0].join(" ");for(let i=1;i<pts.length;i++){const [x1,y1]=pts[i-1], [x2,y2]=pts[i],m=(x1+x2)/2;d+=" C"+m+" "+y1+" "+m+" "+y2+" "+x2+" "+y2}
 const defs=document.createElementNS(ns,"defs"),grad=document.createElementNS(ns,"linearGradient");grad.id="grad-"+key;grad.setAttribute("x1","0");grad.setAttribute("x2","0");grad.setAttribute("y1","0");grad.setAttribute("y2","1");
 for(const [o,opacity] of [["0","0.20"],["1","0"]]){const stop=document.createElementNS(ns,"stop");stop.setAttribute("offset",o);stop.setAttribute("stop-color","#72AAFF");stop.setAttribute("stop-opacity",opacity);grad.append(stop)}
 defs.append(grad);svg.append(defs);
 const fill=document.createElementNS(ns,"path");fill.setAttribute("d",d+" L200 42 L0 42 Z");fill.setAttribute("fill","url(#"+grad.id+")");svg.append(fill);
 const line=document.createElementNS(ns,"path");line.setAttribute("d",d);line.setAttribute("stroke","var(--sky)");line.setAttribute("stroke-width","2");line.setAttribute("vector-effect","non-scaling-stroke");line.setAttribute("stroke-linecap","round");line.setAttribute("fill","none");svg.append(line)
}
function renderRows(){
 const pageCount=Math.max(1,Math.ceil(state.sessions.length/SESSION_PAGE_SIZE));
 sessionPage=Math.max(0,Math.min(sessionPage,pageCount-1));
 const list=$("#session-list"), key=JSON.stringify([state.sessions,state.selected,lang,state.demo,sessionPage]);if(key===lastRows)return;lastRows=key;list.replaceChildren();
 $("#session-count").textContent=tr("{0} session(s)",state.sessions.length);
 if(!state.sessions.length){const e=document.createElement("div");e.className="empty";e.textContent=tr("No runtime yet. Use New runtime (Ctrl+N) to allocate one.");list.append(e)}
 $("#session-pagination").hidden=pageCount<=1;
 $("#sessions-prev").disabled=sessionPage===0;
 $("#sessions-next").disabled=sessionPage>=pageCount-1;
 $("#session-page").textContent=(sessionPage+1)+" / "+pageCount;
 for(const row of state.sessions.slice(sessionPage*SESSION_PAGE_SIZE,(sessionPage+1)*SESSION_PAGE_SIZE)){
   const b=document.createElement("button");b.className="session-row"+(row.name===state.selected?" selected":"");b.setAttribute("aria-pressed",row.name===state.selected?"true":"false");b.type="button";
   const dot=document.createElement("span");dot.className="dot"+(row.status==="expired"?" expired":"");b.append(dot);
   const wrap=document.createElement("span");wrap.className="flex-1 min-w-0";
   const name=document.createElement("span");name.className="block truncate text-sm font-semibold";name.textContent=row.name;wrap.append(name);
   const desc=document.createElement("span");desc.className="block truncate text-xs muted mt-1";desc.textContent=row.runtime.toUpperCase()+" · "+tr(row.status==="expired"?"Expired":"Active");wrap.append(desc);b.append(wrap);
   const rem=document.createElement("span");rem.className="text-[11px] subtle shrink-0";rem.textContent=row.remaining||"—";b.append(rem);
   b.onclick=()=>act("select",{name:row.name});
   b.ondblclick=()=>sessionAction("shell",row.name);
   list.append(b)
 }
 const selected=state.sessions.find(r=>r.name===state.selected);$("#selected-detail").hidden=!selected;
 $("#selected-id").textContent=selected?.name||"";
 $$("[data-session-action]").forEach(b=>{const a=b.dataset.sessionAction;b.disabled=state.demo||!selected||(a==="delete"?selected.status!=="expired":selected.status==="expired")})
}
function paint(){
 if(!state)return;
 $("#demo-badge").classList.toggle("hidden",!state.demo);
 $("#account").textContent=tr(state.demo?"Demo account":state.signed_in?"Signed in to Google":"Not signed in");
 $("#keepalive").disabled=state.demo;$("#keep-state").style.background=state.keepalive?"#2563eb":"#aab0bd";$("#keep-state span").style.transform=state.keepalive?"translateX(12px)":"translateX(0)";
 $("#resource-context").textContent=state.selected||tr("No session selected.");
 $("#status-note").textContent=state.demo?tr("Sample values only — no Google account or GPU is used."):state.reason||(!state.signed_in?tr("Not signed in. Use Sign in (Ctrl+L) — Google's own browser flow."):state.selected&&!state.stats?tr("Awaiting telemetry"):"");
 $("#status-note").title=$("#status-note").textContent;
 $("#terminal-title").textContent=state.terminal_title||tr("Terminal");
 $("#term-status").textContent=state.attached?tr("Connected"):tr("Ready");$("#term-indicator").classList.toggle("connected",state.attached);$("#disconnect").disabled=!state.attached||state.demo;
 const metrics=metricData(state.stats);
 for(const e of $$("[data-metric]")){const key=e.dataset.metric,[v,note]=metrics[key];$(".metric-number",e).textContent=v==null?"—":v.toFixed(1);$(".metric-note",e).textContent=note||tr("Awaiting telemetry");drawChart($(".spark",e),state.history[key]||[],key)}
 $$("[data-action]").forEach(b=>{if(state.demo&&b.dataset.action!=="quit")b.disabled=true;else b.disabled=false});
 renderRows()
}
async function reload(){
 const s=await api("state");
 const localeChanged=s.language!==lang||!hydrated;
 state=s;lang=s.language;
 if(localeChanged){messages=await api("locale");translate();lastRows="";if(term&&!state.attached){term.reset();welcome()}}
 const loc=JSON.stringify(s.languages);
 if(loc!==lastLocale||localeChanged){lastLocale=loc;const menu=$("#locale-menu");menu.replaceChildren();for(const[code,label]of Object.entries(s.languages)){const b=document.createElement("button");b.className="btn";b.textContent=(code===lang?"✓ ":"")+label;b.onclick=async()=>{b.closest("details").open=false;await act("language",{code})};menu.append(b)}}
 $("#locale-label").textContent=s.languages[lang]||lang;
 themePaint(s.theme||currentTheme);
 paint();hydrated=true
}
async function poll(){
 if(!hydrated)return;
 const d=await api("poll?since="+seq+"&generation="+generation);
 if(d.generation!==generation){generation=d.generation;seq=0;if(term){term.reset();if(!d.chunks.length&&!state.attached)welcome()}}
 for(const t of d.chunks)term?.write(t);seq=d.next
}
async function sessionAction(a,name=state?.selected){
 if(!name||state?.demo)return;
 if(["stop","delete"].includes(a)){if(!await confirmAction(tr(a==="stop"?"Release {0}? Its running jobs will end.":"Remove expired local record {0}?",name)))return}
 if(state.attached&&!["stop","delete"].includes(a)&&!await confirmAction(tr("Disconnect the current terminal or command?")))return;
 await act(a,{name});term?.focus()
}
async function globalAction(a){
 if(state?.demo&&a!=="quit")return;
 if(a==="logout"&&!await confirmAction(tr("Sign out of Google and forget local sessions? Existing cloud runtimes may still continue.")))return;
 if(a==="new"&&!await confirmAction(tr("Opening the runtime picker may lead to a billable GPU allocation. Continue?")))return;
 if(["service-install","service-uninstall"].includes(a)&&!await confirmAction(tr("Change the local background service configuration?")))return;
 if(a!=="quit"&&state?.attached&&!await confirmAction(tr("Disconnect the current terminal or command?")))return;
 await act(a);term?.focus()
}
paintIcons();
$("#theme").onclick=changeTheme;$("#keepalive").onclick=async()=>{if(!state.keepalive&&!await confirmAction(tr("Enable keep-alive for active sessions? Quotas and maximum lifetime still apply.")))return;await act("keepalive",{enabled:!state.keepalive})};
$("#clear").onclick=()=>term?.clear();$("#disconnect").onclick=()=>act("disconnect");
$("#sessions-prev").onclick=()=>{sessionPage--;renderRows()};
$("#sessions-next").onclick=()=>{sessionPage++;renderRows()};
$("#refresh").onclick=()=>reload().catch(e=>toast(e.message));
$$("[data-action]").forEach(b=>b.onclick=()=>{let d=b.closest("details");if(d)d.open=false;globalAction(b.dataset.action)});
$$("[data-session-action]").forEach(b=>b.onclick=()=>sessionAction(b.dataset.sessionAction));
document.addEventListener("keydown",e=>{if(e.ctrlKey&&!e.altKey&&!e.shiftKey&&!e.metaKey){const actions={n:()=>globalAction("new"),s:()=>sessionAction("shell"),k:()=>sessionAction("stop"),l:()=>globalAction("login")};if(actions[e.key.toLowerCase()]){e.preventDefault();actions[e.key.toLowerCase()]()}}});
(async()=>{try{bootTerminal();await reload();await poll();setInterval(()=>{if(!busy){busy=true;reload().then(poll).catch(e=>toast(tr(e.message))).finally(()=>busy=false)}},500)}catch(e){toast(e.message)}})();
