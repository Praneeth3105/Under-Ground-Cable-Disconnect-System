"use strict";
const $ = id => document.getElementById(id);
const text = (id, value) => { $(id).textContent = value; };
const badge = (id,value,tone) => { text(id,value); $(id).className="badge "+tone; };
const fmt = n => Number(n).toFixed(2)+" V";
let csrf="", current=null, busy=false, errorMessage="";
const labels=["NORMAL","CABLE BREAKDOWN","SUPPLY FAILURE"];
function time(t){return t?new Date(t).toLocaleString():"—"}
function draw(history){
  const c=$("trend"), w=c.clientWidth || 500, h=260, pixel=window.devicePixelRatio||1;
  c.width=w*pixel;c.height=h*pixel;
  const ctx=c.getContext("2d");ctx.scale(pixel,pixel);
  const left=42,right=13,top=10,bottom=32, plotW=Math.max(10,w-left-right),plotH=h-top-bottom;
  let ceiling=Math.max(6,...history.flatMap(r=>[r.sending,r.receiving]));
  ceiling=Math.ceil(ceiling/2)*2;
  ctx.font="11px system-ui";ctx.textBaseline="middle";
  for(let i=0;i<=4;i++){let y=top+plotH-(i/4)*plotH;
    ctx.strokeStyle="#29394a";ctx.beginPath();ctx.moveTo(left,y);ctx.lineTo(w-right,y);ctx.stroke();
    ctx.fillStyle="#97a8b9";ctx.fillText((ceiling*i/4).toFixed(1)+" V",2,y);
  }
  if(history.length===0){ctx.fillStyle="#97a8b9";ctx.textAlign="center";ctx.fillText("Waiting for real readings",left+plotW/2,top+plotH/2);return}
  function line(key,color){
    ctx.strokeStyle=color;ctx.fillStyle=color;ctx.lineWidth=2.4;ctx.beginPath();
    history.forEach((r,i)=>{let x=left+plotW*i/Math.max(1,history.length-1),y=top+plotH-r[key]/ceiling*plotH;i?ctx.lineTo(x,y):ctx.moveTo(x,y)});
    ctx.stroke();
    if(history.length===1){let y=top+plotH-history[0][key]/ceiling*plotH;ctx.beginPath();ctx.arc(left,y,3,0,Math.PI*2);ctx.fill()}
  }
  line("sending","#79aefc");line("receiving","#42d4c1");
  ctx.fillStyle="#97a8b9";ctx.textAlign="left";ctx.fillText(new Date(history[0].recorded_at).toLocaleTimeString(),left,h-10);
  ctx.textAlign="right";ctx.fillText(new Date(history.at(-1).recorded_at).toLocaleTimeString(),w-right,h-10);
}
function endpoint(id,statusId,voltage,kind,online){
  $(id).className="endpoint"+(online?" "+kind:"");
  text(statusId,online?statusId==="send-status"?(kind==="missing"?"Supply voltage missing":"Voltage present"):(kind==="missing"?"Receiving voltage missing":kind==="present"?"Voltage present":"Voltage low / abnormal"):"Reading stale / unavailable");
}
function render(s){
 current=s;csrf=s.csrf||csrf;
 const d=s.latest, live=s.online&&!!d, status=d?.status||"WAITING";
 badge("connection",live?"● Live":"Offline / stale",live?"good":"bad");
 text("affected",live?(d.affected_end||"Checking"):"Unknown — stale");
 text("timestamp",d?"Last sample: "+time(d.recorded_at):"Waiting for samples");
 badge("rule",live?status:"STALE / WAITING",!live?"muted":status==="NORMAL"?"good":status==="INITIALIZING"?"warn":"bad");
 text("send",d?fmt(d.sending):"—");text("receive",d?fmt(d.receiving):"—");
 text("loss",d?fmt(Math.max(0,d.sending-d.receiving)):"—");
 text("drop",d&&d.sending>=1?(Math.max(0,d.sending-d.receiving)/d.sending*100).toFixed(1)+"%":"N/A");
 text("buzzer",live?(d.buzzer?"ON":"OFF"):"Unknown");text("total",s.total);
 const missing1=d&&d.sending<1, missing2=d&&d.receiving<(d.sending>=1?d.sending*.1:1);
 const unstable=d&&d.status!==d.candidate;
 const abnormal2=d&&d.sending>=1&&!missing2&&(d.receiving/d.sending<.85||d.receiving/d.sending>1.15);
 endpoint("send-node","send-status",d?.sending,missing1?"missing":"present",live);
 endpoint("receive-node","receive-status",d?.receiving,missing2?"missing":abnormal2?"weak":"present",live);
 let line="link",sym="·",linkLabel="Waiting",diagnosis=s.connection_message||"No fresh reading. Last values are historical.",tone="muted";
 if(live){
   if(missing1&&missing2){line+=" broken";sym="×";linkLabel="Supply missing";diagnosis="Both Sensor 1 and Sensor 2 show missing voltage. Check the 5V adapter and input connection; cable continuity is unknown until supply returns.";tone="bad"}
   else if(missing1){line+=" weak";sym="!";linkLabel="Source check";diagnosis="Sensor 1 (sending end) voltage is missing but Sensor 2 has voltage. Inspect sensor wiring and unintended power sources.";tone="bad"}
   else if(missing2){line+=" broken";sym="×";linkLabel="Possible cable break";diagnosis="Sensor 2 (receiving end) has lost voltage while Sensor 1 still has supply. Possible open cable between the two sensors, or a receiving sensor connection fault.";tone="bad"}
   else if(status==="NORMAL"&&!unstable){line+=" connected";sym="✓";linkLabel="Voltage reaches end";diagnosis="Both ends have voltage. No significant voltage loss detected.";tone="good"}
   else if(abnormal2){line+=" weak";sym="!";linkLabel="Voltage abnormal";diagnosis="Sensor 2 voltage differs from Sensor 1. Check voltage drop or sensor connections.";tone="warn"}
   else {line+=" weak";sym="…";linkLabel="Confirming";diagnosis="Readings are settling. Waiting for a confirmed condition.";tone="warn"}
   if(unstable)diagnosis+=" Hardware alarm is confirming the state.";
 }
 $("link").className=line;text("link-symbol",sym);text("link-label",linkLabel);$("diagnosis").className="diagnosis "+tone;text("diagnosis",diagnosis);
 draw(s.history||[]);
 const p=s.prediction||{}, m=s.model_report;
 badge("model-state",m?"Trained":"Not trained",m?"good":"muted");
 text("prediction",p.label||"—");text("prediction-reason",p.reason||"Awaiting data");
 text("confidence",typeof p.score==="number"?(p.score*100).toFixed(1)+"%":"—");
 text("accuracy",m?(m.accuracy*100).toFixed(1)+"%":"—");text("test-sessions",m?m.test_sessions:"—");text("train-rows",m?m.train_rows:"—");text("test-rows",m?m.test_rows:"—");
 badge("record-status",s.session?"Recording":"Idle",s.session?"good":"muted");
 text("session-info",s.session?s.session.label+" · "+s.session.count+" verified-label samples. Stop before changing hardware." :s.session_notice||"No active recording.");
 $("start").disabled=busy||!!s.session||!live||s.training||status==="INITIALIZING";
 $("stop").disabled=busy||!s.session;$("label").disabled=!!s.session;
 $("train").disabled=busy||!!s.session||s.training||labels.some(l=>(s.eligible_sessions[l]||0)<s.min_sessions);
 text("training-result",errorMessage||s.training_message||"Minimum: "+s.min_sessions+" separate sessions per class, "+s.min_rows+" samples each.");
 const prog=$("progress");prog.replaceChildren();
 labels.forEach(l=>{const n=s.eligible_sessions[l]||0; const row=document.createElement("div");row.className="progress-row";const name=document.createElement("span");name.textContent=l;const count=document.createElement("small");count.textContent=n+"/"+s.min_sessions+" sessions · "+(s.labeled_counts[l]||0)+" rows";const bar=document.createElement("progress");bar.max=s.min_sessions;bar.value=Math.min(n,s.min_sessions);row.append(name,count,bar);prog.append(row)});
 badge("telegram-state",s.telegram_configured?"Configured":"Not configured",s.telegram_configured?"good":"muted");text("telegram-info",s.telegram);text("pending",s.pending_alerts);
 const events=$("events");events.replaceChildren();
 if(!s.events.length){const p=document.createElement("p");p.textContent="No queued notifications yet.";events.append(p)}
 s.events.forEach(e=>{const div=document.createElement("article");div.className="event";const h=document.createElement("strong");h.textContent=e.sent_at?"Delivered to Telegram":"Pending delivery";const pre=document.createElement("pre");pre.textContent=e.message;const small=document.createElement("small");small.textContent=time(e.created_at)+" · "+e.attempts+" failed attempt(s)";div.append(h,pre,small);events.append(div)});
}
async function update(){
 try{const r=await fetch("/api/state",{cache:"no-store"});if(!r.ok)throw Error("Dashboard unavailable");render(await r.json())}
 catch(e){badge("connection","Dashboard offline","bad");badge("rule","STALE / WAITING","muted");text("buzzer","Unknown");text("affected","Unknown — stale");text("diagnosis","Laptop dashboard connection lost. Readings may be stale.");$("diagnosis").className="diagnosis bad";text("prediction","—");text("confidence","—");text("prediction-reason","Waiting for dashboard connection");$("send-node").className="endpoint";$("receive-node").className="endpoint";text("send-status","Reading stale");text("receive-status","Reading stale");$("link").className="link";text("link-label","Stale");text("link-symbol","·");["start","stop","train"].forEach(id=>$(id).disabled=true)}
}
async function action(path,data={}){
 busy=true;errorMessage="";if(current)render(current);
 try{const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json","X-CableGuard-Token":csrf},body:JSON.stringify(data)});const j=await r.json();if(!r.ok)throw Error(j.error||"Action failed")}
 catch(e){errorMessage=e.message;text("training-result",errorMessage)}
 finally{busy=false;await update()}
}
$("start").onclick=()=>action("/api/session/start",{label:$("label").value});
$("stop").onclick=()=>action("/api/session/stop");
$("train").onclick=()=>action("/api/train");
window.addEventListener("resize",()=>current&&draw(current.history||[]));
async function tick(){await update();setTimeout(tick,1000)}tick();
