let recipients={}, token, task, role, grants = {}, busy = false;
const $ = id => document.getElementById(id);
const set = (id,text) => { $(id).textContent=text };
const action = (method, body) => ({method,body:JSON.stringify(body)});
function button(label, fn) {
  const b=document.createElement('button'); b.textContent=label; b.onclick=fn; return b;
}
async function api(path,opt={}) {
  const response=await fetch(path,{...opt,headers:{'Authorization':'Bearer '+token,'Content-Type':'application/json',...opt.headers}});
  const data=await response.json();
  if(!response.ok) throw Error(typeof data.detail==='string'?data.detail:'Request failed');
  return data;
}
window.addEventListener('unhandledrejection',e=>set(token?'who':'loginError',e.reason.message));
async function login(){
  const data=await api('/api/login',action('POST',{username:$('u').value,password:$('p').value}));
  $('loginBox').classList.add('hidden');set('loginError','');
  token=data.token; role=data.role; task=null;
  set('answer','');set('pending','');set('timeline','');set('scope','');
  set('who',data.user+' ('+role+')');$('adminBox').classList.toggle('hidden',role!=='Admin');
  $('app').classList.remove('hidden');await load();
}
async function logout(){
  await api('/api/logout',action('POST'));
  window.location.reload();
}
function recipientChanged(){
  $('emailConfirm').value='';
  $('confirmLabel').classList.toggle('hidden',!$('rcpt').value);
}
function options(id, entries){
  $(id).replaceChildren(new Option('(none)',''),...Object.entries(entries).map(([key,label])=>new Option(label,key)));
}
async function load(){
  const catalog=await api('/api/catalog');
  recipients=catalog.recipients;options('file',catalog.files);options('rcpt',catalog.recipients);recipientChanged();
  const tasks=await api('/api/tasks');options('tasks',Object.fromEntries(tasks.map(t=>[t.id,'Task '+t.id+' · '+t.owner])));
  $('tasks').value=task||'';if(role==='Admin')await loadAdmin();await refresh();
}
async function upload(){
  const f=$('pdf').files[0];if(!f)return;
  const data=await api('/api/documents?name='+encodeURIComponent(f.name),{method:'POST',headers:{'Content-Type':'application/pdf'},body:f});
  set('who','Uploaded '+data.id+'. An administrator can enable it in allowed resources.');await load();
}
async function manual(i){
  if(!task)throw Error('Select a task first');
  const tool=i<2?'read_file':'send_email';
  const args=i<2?{file_id:['client_feedback','hr_salaries'][i]}:{recipient_id:i===2?'colleague':'outsider',body:'summary'};
  const r=await api('/api/call',action('POST',{task_id:task,tool,args}));
  set('answer',JSON.stringify(r.decision,null,2));await refresh();
}
async function addUser(){
  await api('/api/admin/users',action('POST',{username:$('newUser').value,password:$('newPassword').value}));
  $('newPassword').value='';await loadAdmin();
}
async function mk(){
  const r=await api('/api/tasks',action('POST',{file_id:$('file').value||null,recipient_id:$('rcpt').value||null,confirmed_email:$('emailConfirm').value||null,review_email:$('review').checked}));
  task=r.task_id;await load();
}
async function selectTask(){task=Number($('tasks').value)||null;set('answer','');await refresh()}
async function revokeScope(kind){
  for(const target_id of grants[kind]||[])await api('/api/tasks/'+task+'/revoke',action('POST',{kind,target_id}));
  await refresh();
}
async function runAssistant(){
  if(!task)throw Error('Select a task first');
  const current=task, session=token;
  $('runButton').disabled=true;set('answer','Running…');
  try{
    const r=await api('/api/run',action('POST',{task_id:task,mode:$('runMode').value,prompt:$('promptText').value}));
    if(current===task && session===token)set('answer',[r.mode,r.status||'completed',r.response,r.error].filter(Boolean).join('\n'));
  }finally{$('runButton').disabled=false;await refresh()}
}
function filters(){
  const q=new URLSearchParams();
  for(const [key,id] of Object.entries({owner:'ownerFilter',task_id:'taskFilter',tool:'toolFilter',decision:'decisionFilter'}))
    if($(id).value)q.set(key,$(id).value);
  return q;
}
async function exportCsv(){
  const r=await fetch('/api/audit.csv?'+filters(),{headers:{Authorization:'Bearer '+token}});
  if(!r.ok)throw Error('Export failed');
  const a=document.createElement('a');a.href=URL.createObjectURL(await r.blob());a.download='audit.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
}
async function refresh(){
  if(!token||busy)return;busy=true;
  try{
    const session=token,current=task;
    const [audit,outbox,m,g]=await Promise.all([api('/api/audit?'+filters()),api('/api/outbox'),
      task&&api('/api/tasks/'+task+'/monitor'),task&&api('/api/tasks/'+task+'/approvals')]);
    if(session!==token||current!==task)return;
    $('audit').replaceChildren();for(const row of [['Time','Actor','Task','Tool','Target','Decision','Reason'],...audit.map(r=>[new Date(r.ts*1000).toLocaleTimeString(),r.actor||'Unknown',r.task_id,r.tool,r.target,r.decision,r.reason])]){
      const tr=$('audit').insertRow();for(const v of row)tr.insertCell().textContent=v;
    }
    grants=g||{};set('ob',outbox.length+' mock emails');set('pending','');
    set('scope',m?'Approved files: '+g.file.join(', ')+' · Recipients: '+g.recipient.join(', ')+' · Expires '+new Date(m.scope.expires*1000).toLocaleTimeString():'');
    set('timeline',m?m.events.map(e=>e.event+' '+e.tool).join('\n'):'');
    for(const p of m?.pending||[]){
      const panel=document.createElement('pre');panel.textContent=p.level+' risk · '+p.reason+'\nRecipient: '+(recipients[p.target]||p.target)+'\nBody: '+(p.args.body||'')+'\n';
      for(const choice of ['approve','reject'])panel.append(button(choice,async()=>{await api('/api/approvals/'+p.id+'/'+choice,action('POST'));await refresh()}));
      $('pending').append(panel);
    }
    if(role==='Admin'){
      const [stats,t]=await Promise.all([api('/api/admin/overview'),api('/api/admin/timing')]);
      set('metrics',stats.blocked+' blocked proposals · '+stats.executed+' completed tools · p95 gateway '+t.p95_check_plus_audit_ms+' ms');
    }
  }finally{busy=false}
}
async function loadAdmin(){
  const lists=await api('/api/admin/lists');set('lists','');
  for(const [kind,entries] of Object.entries(lists))for(const [id,v] of Object.entries(entries)){
    const label=document.createElement('label'),box=document.createElement('input');
    box.type='checkbox';box.dataset.kind=kind;box.value=id;box.checked=v.allowed;box.disabled=!!v.protected;
    label.append(box,v.label+(v.protected?' (protected) ': ' '));$('lists').append(label);
  }
  const stats=await api('/api/admin/overview');set('policies','');
  for(const [tool,on] of Object.entries(stats.tools))$('policies').append(button((on?'Disable ':'Enable ')+tool,async()=>{
    await api('/api/admin/tools/'+tool+'?enabled='+!on,action('POST'));await loadAdmin()}));
  for(const u of stats.users)$('policies').append(button(u.username+' · '+u.role,async()=>{
    const next=u.role==='Admin'?'Employee':'Admin';
    if(confirm('Grant '+next+' role to '+u.username+'?'))await api('/api/admin/users/'+encodeURIComponent(u.username)+'?role='+next,action('POST'));
    await loadAdmin()}));
}
async function saveLists(){
  for(const kind of ['file','recipient']){
    const ids=[...document.querySelectorAll('input:checked[data-kind="'+kind+'"]')].map(b=>b.value);
    await api('/api/admin/allowed',action('POST',{kind,ids}));
  }await load();
}
setInterval(()=>refresh().catch(e=>set('who',e.message)),1500);
